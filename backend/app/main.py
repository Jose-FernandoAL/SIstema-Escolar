from contextlib import asynccontextmanager
from datetime import date
from datetime import datetime, timezone
from io import BytesIO
import json
import re
import secrets
from typing import Annotated
from uuid import UUID, uuid4

import jwt
from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Response, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field, field_validator
from pypdf import PdfReader
from sqlalchemy import func, inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, load_only

from .database import Base, SessionLocal, engine, get_db
from .exam_scanner import make_answer_sheet_pdf, read_uploaded_sheets
from .models import ClassSubject, Exam, ExamSheet, Grade, SchoolClass, Student, Subject, Teacher, User
from .security import decode_token, hash_password, issue_token, verify_password
from .settings import settings


def normalize_cpf(value: str) -> str:
    digits = re.sub(r"\D", "", value)
    if len(digits) != 11 or len(set(digits)) == 1:
        raise ValueError("Informe um CPF válido com 11 dígitos")
    numbers = [int(char) for char in digits]
    first = (sum(number * weight for number, weight in zip(numbers[:9], range(10, 1, -1))) * 10) % 11
    first = 0 if first == 10 else first
    second = (sum(number * weight for number, weight in zip(numbers[:10], range(11, 1, -1))) * 10) % 11
    second = 0 if second == 10 else second
    if numbers[9:] != [first, second]:
        raise ValueError("Informe um CPF válido com 11 dígitos")
    return digits


class LoginInput(BaseModel):
    # Admins/teachers use e-mail; students may use their 11-digit CPF.
    email: str = Field(min_length=3, max_length=255)
    password: str


class PasswordChangeInput(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class ClassInput(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    grade_level: int = Field(ge=1, le=12)
    section: str = Field(min_length=1, max_length=8)
    academic_year: int = Field(default_factory=lambda: date.today().year, ge=2020, le=2100)
    is_active: bool = True


class ClassPatch(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=80)
    grade_level: int | None = Field(default=None, ge=1, le=12)
    section: str | None = Field(default=None, min_length=1, max_length=8)
    academic_year: int | None = Field(default=None, ge=2020, le=2100)
    is_active: bool | None = None


class StudentInput(BaseModel):
    full_name: str = Field(min_length=2, max_length=140)
    cpf: str
    registration_number: str = Field(min_length=1, max_length=40)
    class_id: UUID

    @field_validator("cpf")
    @classmethod
    def valid_cpf(cls, value: str) -> str:
        return normalize_cpf(value)


class StudentPatch(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=140)
    cpf: str | None = None
    registration_number: str | None = Field(default=None, min_length=1, max_length=40)
    class_id: UUID | None = None
    is_active: bool | None = None

    @field_validator("cpf")
    @classmethod
    def valid_cpf(cls, value: str | None) -> str | None:
        if value is None:
            raise ValueError("O CPF é obrigatório")
        return normalize_cpf(value)


class TeacherInput(BaseModel):
    full_name: str = Field(min_length=2, max_length=140)
    cpf: str
    staff_number: str | None = Field(default=None, max_length=40)

    @field_validator("cpf")
    @classmethod
    def valid_cpf(cls, value: str) -> str:
        return normalize_cpf(value)


class TeacherPatch(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=140)
    cpf: str | None = None
    staff_number: str | None = Field(default=None, max_length=40)
    is_active: bool | None = None

    @field_validator("cpf")
    @classmethod
    def valid_cpf(cls, value: str | None) -> str | None:
        if value is None:
            raise ValueError("O CPF é obrigatório")
        return normalize_cpf(value)


class AssignmentInput(BaseModel):
    class_id: UUID
    teacher_id: UUID
    subject_id: UUID | None = None
    subject_name: str | None = Field(default=None, max_length=100)


class AssignmentPatch(BaseModel):
    teacher_id: UUID | None = None
    is_active: bool | None = None


class GradeInput(BaseModel):
    student_id: UUID
    class_subject_id: UUID
    evaluation_name: str = Field(min_length=1, max_length=100)
    term: str
    score: float = Field(ge=0, le=10)

    @field_validator("term")
    @classmethod
    def valid_term(cls, value: str) -> str:
        if value not in {"1º Bimestre", "2º Bimestre", "3º Bimestre", "4º Bimestre"}:
            raise ValueError("Período inválido")
        return value


class GradePatch(BaseModel):
    evaluation_name: str | None = Field(default=None, min_length=1, max_length=100)
    term: str | None = None
    score: float | None = Field(default=None, ge=0, le=10)


bearer = HTTPBearer(auto_error=False)


@asynccontextmanager
async def lifespan(_: FastAPI):
    if inspect(engine).has_table("students"):
        columns = {column["name"] for column in inspect(engine).get_columns("students")}
        if "cpf" not in columns:
            with engine.begin() as connection:
                connection.execute(text("ALTER TABLE students ADD COLUMN cpf VARCHAR(11)"))
    Base.metadata.create_all(bind=engine)
    with engine.begin() as connection:
        connection.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_students_cpf ON students (cpf)"))
        teacher_columns = {column["name"] for column in inspect(engine).get_columns("teachers")}
        if "cpf" not in teacher_columns:
            connection.execute(text("ALTER TABLE teachers ADD COLUMN cpf VARCHAR(11)"))
        connection.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_teachers_cpf ON teachers (cpf)"))
    if settings.initial_admin_email and settings.initial_admin_password and settings.secret_key:
        with SessionLocal() as db:
            if db.scalar(select(User.id).where(User.role == "admin").limit(1)) is None:
                email = settings.initial_admin_email.strip().lower()
                db.add(User(
                    full_name=settings.initial_admin_name.strip() or "Secretaria",
                    email=email,
                    password_hash=hash_password(settings.initial_admin_password),
                    role="admin",
                ))
                db.commit()
    yield


app = FastAPI(title="EJRC · API escolar", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


def db_session() -> Session:
    yield from get_db()


def current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    db: Annotated[Session, Depends(db_session)],
) -> User:
    if not credentials or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="Entre para continuar")
    try:
        user_id = decode_token(credentials.credentials)
    except (ValueError, RuntimeError, jwt.PyJWTError):
        raise HTTPException(status_code=401, detail="Sessão inválida ou expirada") from None
    user = db.get(User, user_id)
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="Conta inativa ou sessão inválida")
    return user


CurrentUser = Annotated[User, Depends(current_user)]
Database = Annotated[Session, Depends(db_session)]


def require_roles(user: User, *allowed: str) -> None:
    if user.role not in allowed:
        raise HTTPException(status_code=403, detail="Você não tem permissão para esta ação")


def commit_or_conflict(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Já existe um cadastro com esses dados") from exc


def user_json(user: User) -> dict:
    return {"id": str(user.id), "full_name": user.full_name, "email": user.email, "role": user.role, "is_active": user.is_active}


def class_json(row: SchoolClass) -> dict:
    return {"id": str(row.id), "name": row.name, "grade_level": row.grade_level, "section": row.section, "academic_year": row.academic_year, "is_active": row.is_active}


def student_json(
    db: Session, row: Student, include_cpf: bool = True,
    user: User | None = None, school_class: SchoolClass | None = None,
) -> dict:
    user = user or db.get(User, row.user_id)
    school_class = school_class or db.get(SchoolClass, row.class_id)
    return {
        "id": str(row.id), "user_id": str(row.user_id), "cpf": row.cpf if include_cpf else None, "registration_number": row.registration_number,
        "is_active": row.is_active, "class_id": str(row.class_id),
        "profile": {"full_name": user.full_name} if user else None,
        "class": {"name": school_class.name} if school_class else None,
    }


def extract_pdf_student_groups(pdf: UploadFile) -> tuple[dict[str, list[dict[str, str]]], int | None]:
    try:
        pdf.file.seek(0)
        reader = PdfReader(pdf.file)
        page_texts = [page.extract_text() or "" for page in reader.pages]
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Não foi possível ler o PDF enviado") from exc
    if not any(text.strip() for text in page_texts):
        raise HTTPException(status_code=400, detail="O PDF não contém texto selecionável. Exporte a lista como PDF com texto, não como imagem.")

    groups: dict[str, list[dict[str, str]]] = {}
    group_statuses: dict[str, list[str]] = {}
    current_group: str | None = None
    table_mode: str | None = None
    roster_row = re.compile(r"^\s*(\d{5,10})\s+(.+?)\s+\d{2}/\d{2}/\d{4}\s+\d+\s*$")
    source_class = re.compile(r"^\s*[123]\s*ANO\b.*$", re.IGNORECASE)
    simple_groups: list[dict[str, str]] = []

    for page_text in page_texts:
        for raw_line in page_text.splitlines():
            line = " ".join(raw_line.replace("\u00a0", " ").split()).strip()
            if not line:
                continue
            if source_class.match(line):
                current_group = line
                groups.setdefault(current_group, [])
                group_statuses.setdefault(current_group, [])
                continue
            lower_line = line.casefold()
            if "matrícula nome data de nascimento" in lower_line or "matricula nome data de nascimento" in lower_line:
                table_mode = "roster"
                continue
            if "sexo situação raça/cor" in lower_line or "sexo situacao raca/cor" in lower_line:
                table_mode = "status"
                continue
            if "procedência modalidade/curso" in lower_line or "procedencia modalidade/curso" in lower_line:
                table_mode = "course"
                continue
            if "nome" in lower_line and ("matr" in lower_line or "registro" in lower_line):
                continue
            if table_mode == "status" and current_group:
                status_match = re.match(r"^\s*[FM]\s+(Matriculado|Transferido|Remanejado)\b", line, re.IGNORECASE)
                if status_match:
                    group_statuses[current_group].append(status_match.group(1).casefold())
                continue
            roster_match = roster_row.match(line)
            if roster_match and table_mode != "status":
                group_name = current_group or "Lista completa"
                groups.setdefault(group_name, []).append({
                    "registration_number": roster_match.group(1),
                    "full_name": roster_match.group(2).strip(),
                })
                continue

            # Generic text PDFs use one row per student: Nome | Matrícula.
            if current_group:
                continue
            parts = [part.strip() for part in re.split(r"\s*[|;\t]\s*", line, maxsplit=1)]
            if len(parts) < 2:
                parts = line.rsplit(maxsplit=1)
            if len(parts) == 2 and parts[0] and parts[1] and not re.search(r"\d{2}/\d{2}/\d{4}", line):
                simple_groups.append({"full_name": parts[0], "registration_number": parts[1]})

    if simple_groups and not any(groups.values()):
        groups["Lista completa"] = simple_groups
    # The report prints each roster and its status table on separate pages in
    # the same order. Use statuses only when the row counts line up exactly.
    for group_name, rows in groups.items():
        statuses = group_statuses.get(group_name, [])
        if len(statuses) == len(rows):
            for row, student_status in zip(rows, statuses):
                row["enrollment_status"] = student_status
        else:
            for row in rows:
                row["enrollment_status"] = "matriculado"
    groups = {name: rows for name, rows in groups.items() if rows}
    if not groups:
        raise HTTPException(status_code=400, detail="Não encontrei alunos. O PDF deve ter uma lista de Nome | Matrícula ou o relatório Alunos das Turmas.")
    report_year_match = re.search(r"\b(20\d{2})\b", page_texts[0])
    report_year = int(report_year_match.group(1)) if report_year_match else None
    return groups, report_year


def parse_pdf_students(pdf: UploadFile, db: Session, class_id: UUID, source_group: str) -> list[dict]:
    school_class = db.get(SchoolClass, class_id)
    if not school_class or not school_class.is_active:
        raise HTTPException(status_code=400, detail="Selecione uma turma ativa para a importação")
    groups, report_year = extract_pdf_student_groups(pdf)
    if source_group not in groups:
        raise HTTPException(status_code=400, detail="Selecione uma turma de origem válida do PDF")
    source_match = re.match(r"^\s*([1-3])\s*ANO\b.*-\s*([A-J])\s*$", source_group, re.IGNORECASE)
    if source_match:
        source_grade, source_section = int(source_match.group(1)), source_match.group(2).upper()
        if school_class.grade_level != source_grade or school_class.section.upper() != source_section:
            raise HTTPException(status_code=400, detail=f"O grupo {source_group} corresponde à turma {source_grade} Ano {source_section}; não pode ser importado em {school_class.name}.")
        if report_year and school_class.academic_year != report_year:
            raise HTTPException(status_code=400, detail=f"O PDF é do ano letivo {report_year}; selecione uma turma desse ano.")
    parsed = [{**student, "class_id": school_class.id} for student in groups[source_group]]
    errors: list[str] = []
    seen_registrations: set[str] = set()
    for student in parsed:
        registration = student["registration_number"].casefold()
        if registration in seen_registrations:
            errors.append(f"Matrícula repetida no arquivo: {student['registration_number']}.")
        seen_registrations.add(registration)
        if db.scalar(select(Student.id).where(func.lower(Student.registration_number) == registration)):
            errors.append(f"Matrícula já cadastrada: {student['registration_number']}.")
    if errors:
        raise HTTPException(status_code=400, detail={"message": "O PDF tem dados que precisam ser corrigidos; nenhum aluno foi cadastrado.", "errors": errors})
    return parsed


def teacher_json(db: Session, row: Teacher) -> dict:
    user = db.get(User, row.user_id)
    return {
        "id": str(row.id), "user_id": str(row.user_id), "cpf": row.cpf, "staff_number": row.staff_number,
        "is_active": row.is_active,
        "profile": {"id": str(user.id), "full_name": user.full_name} if user else None,
    }


def assignment_json(db: Session, row: ClassSubject) -> dict:
    school_class, subject = db.get(SchoolClass, row.class_id), db.get(Subject, row.subject_id)
    teacher = db.get(Teacher, row.teacher_id)
    user = db.get(User, teacher.user_id) if teacher else None
    return {
        "id": str(row.id), "class_id": str(row.class_id), "teacher_id": str(row.teacher_id),
        "subject_id": str(row.subject_id), "is_active": row.is_active,
        "class": {"name": school_class.name} if school_class else None,
        "subject": {"name": subject.name} if subject else None,
        "teacher": {"id": str(teacher.id), "profile_id": str(user.id), "profile": {"full_name": user.full_name}} if teacher and user else None,
    }


def grade_json(db: Session, row: Grade) -> dict:
    student = db.get(Student, row.student_id)
    assignment = db.get(ClassSubject, row.class_subject_id)
    student_user = db.get(User, student.user_id) if student else None
    school_class = db.get(SchoolClass, student.class_id) if student else None
    subject = db.get(Subject, assignment.subject_id) if assignment else None
    return {
        "id": str(row.id), "student_id": str(row.student_id), "class_subject_id": str(row.class_subject_id),
        "evaluation_name": row.evaluation_name, "term": row.term, "score": float(row.score),
        "student": {"registration_number": student.registration_number, "profile": {"full_name": student_user.full_name}} if student and student_user else None,
        "assignment": {"class": {"name": school_class.name} if school_class else None, "subject": {"name": subject.name} if subject else None} if assignment else None,
    }


def teacher_assignment_ids(db: Session, user: User) -> list[UUID]:
    return list(db.scalars(
        select(ClassSubject.id).join(Teacher, Teacher.id == ClassSubject.teacher_id)
        .where(Teacher.user_id == user.id, Teacher.is_active, ClassSubject.is_active)
    ).all())


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok", "database": "neon-postgresql" if settings.database_url else "local-sqlite"}


@app.post("/api/auth/login")
def login(payload: LoginInput, db: Database) -> dict:
    identifier = payload.email.strip()
    cpf_digits = re.sub(r"\D", "", identifier)
    if len(cpf_digits) == 11:
        student = db.scalar(select(Student).where(Student.cpf == cpf_digits))
        teacher = db.scalar(select(Teacher).where(Teacher.cpf == cpf_digits)) if not student else None
        account_id = student.user_id if student else teacher.user_id if teacher else None
        user = db.get(User, account_id) if account_id else None
    else:
        user = db.scalar(select(User).where(func.lower(User.email) == identifier.lower()))
    if not user or not user.is_active or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="E-mail/CPF ou senha incorretos")
    try:
        token = issue_token(user.id)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail="Configure a chave segura da API") from exc
    return {"access_token": token, "token_type": "bearer", "user": user_json(user)}


@app.get("/api/auth/me")
def me(user: CurrentUser) -> dict:
    return user_json(user)


@app.post("/api/auth/change-password")
def change_password(payload: PasswordChangeInput, user: CurrentUser, db: Database) -> dict:
    require_roles(user, "admin")
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status_code=400, detail="A senha atual está incorreta")
    if verify_password(payload.new_password, user.password_hash):
        raise HTTPException(status_code=400, detail="Escolha uma senha diferente da atual")
    user.password_hash = hash_password(payload.new_password)
    db.commit()
    return {"message": "Senha alterada com sucesso"}


@app.get("/api/dashboard")
def dashboard(user: CurrentUser, db: Database) -> dict:
    if user.role == "admin":
        return {
            "classes": db.scalar(select(func.count()).select_from(SchoolClass).where(SchoolClass.is_active)) or 0,
            "students": db.scalar(select(func.count()).select_from(Student).where(Student.is_active)) or 0,
            "teachers": db.scalar(select(func.count()).select_from(Teacher).where(Teacher.is_active)) or 0,
            "grades": db.scalar(select(func.count()).select_from(Grade)) or 0,
        }
    if user.role == "student":
        student = db.scalar(select(Student).where(Student.user_id == user.id))
        if not student:
            return {"recent_grades": []}
        rows = db.scalars(select(Grade).where(Grade.student_id == student.id).order_by(Grade.created_at.desc()).limit(5)).all()
        return {"recent_grades": [grade_json(db, row) for row in rows]}
    return {"assignments": len(teacher_assignment_ids(db, user))}


@app.get("/api/classes")
def list_classes(user: CurrentUser, db: Database) -> list[dict]:
    query = select(SchoolClass).order_by(SchoolClass.grade_level, SchoolClass.section)
    if user.role == "student":
        student = db.scalar(select(Student).where(Student.user_id == user.id))
        query = query.where(SchoolClass.id == (student.class_id if student else None))
    elif user.role == "teacher":
        class_ids = select(ClassSubject.class_id).join(Teacher).where(Teacher.user_id == user.id, ClassSubject.is_active)
        query = query.where(SchoolClass.id.in_(class_ids))
    return [class_json(row) for row in db.scalars(query).all()]


@app.post("/api/classes", status_code=201)
def create_class(payload: ClassInput, user: CurrentUser, db: Database) -> dict:
    require_roles(user, "admin")
    row = SchoolClass(
        name=payload.name.strip(), grade_level=payload.grade_level,
        section=payload.section.strip().upper(), academic_year=payload.academic_year,
        is_active=payload.is_active,
    )
    db.add(row)
    commit_or_conflict(db)
    return class_json(row)


@app.patch("/api/classes/{class_id}")
def update_class(class_id: UUID, payload: ClassPatch, user: CurrentUser, db: Database) -> dict:
    require_roles(user, "admin")
    row = db.get(SchoolClass, class_id)
    if not row: raise HTTPException(404, "Turma não encontrada")
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(row, key, value.strip().upper() if key == "section" and value else value.strip() if key == "name" and value else value)
    commit_or_conflict(db)
    return class_json(row)


@app.get("/api/students")
def list_students(user: CurrentUser, db: Database) -> list[dict]:
    require_roles(user, "admin", "teacher")
    query = (select(Student, User, SchoolClass)
             .join(User, User.id == Student.user_id)
             .join(SchoolClass, SchoolClass.id == Student.class_id)
             .order_by(Student.registration_number))
    if user.role == "teacher":
        class_ids = select(ClassSubject.class_id).join(Teacher).where(Teacher.user_id == user.id, ClassSubject.is_active)
        query = query.where(Student.class_id.in_(class_ids))
    rows = db.execute(query).all()
    return [student_json(db, student, include_cpf=user.role == "admin", user=account, school_class=school_class)
            for student, account, school_class in rows]


@app.post("/api/students", status_code=201)
def create_student(payload: StudentInput, user: CurrentUser, db: Database) -> dict:
    require_roles(user, "admin")
    school_class = db.get(SchoolClass, payload.class_id)
    if not school_class or not school_class.is_active: raise HTTPException(400, "Selecione uma turma ativa")
    email = f"{payload.cpf}@aluno.ejrc.invalid"
    account = User(full_name=payload.full_name.strip(), email=email, password_hash=hash_password(payload.cpf[-4:]), role="student")
    db.add(account); db.flush()
    row = Student(user_id=account.id, cpf=payload.cpf, registration_number=payload.registration_number.strip(), class_id=payload.class_id)
    db.add(row)
    commit_or_conflict(db)
    return student_json(db, row)


@app.post("/api/students/import-pdf/preview")
def preview_students_pdf(user: CurrentUser, db: Database, file: UploadFile = File(...)) -> dict:
    require_roles(user, "admin")
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Selecione um arquivo PDF")
    groups, report_year = extract_pdf_student_groups(file)
    group_rows = []
    classes_by_key = {
        (row.grade_level, row.section.upper(), row.academic_year): row
        for row in db.scalars(select(SchoolClass).where(SchoolClass.is_active.is_(True))).all()
    }
    for name, rows in groups.items():
        source_match = re.match(r"^\s*([1-3])\s*ANO\b.*-\s*([A-J])\s*$", name, re.IGNORECASE)
        target = None
        grade = section = None
        if source_match:
            grade, section = int(source_match.group(1)), source_match.group(2).upper()
            target_year = report_year or date.today().year
            target = classes_by_key.get((grade, section, target_year))
        group_rows.append({
            "id": name, "name": name, "student_count": len(rows),
            "grade_level": grade, "section": section,
            "target_class_id": str(target.id) if target else None,
            "target_class_name": target.name if target else None,
            "target_academic_year": report_year or date.today().year if grade else None,
        })
    return {
        "groups": group_rows,
        "total": sum(len(rows) for rows in groups.values()),
        "report_year": report_year,
    }


@app.post("/api/students/import-pdf", status_code=201)
def import_students_pdf(
    user: CurrentUser, db: Database, file: UploadFile = File(...), class_id: UUID = Form(...), source_group: str = Form(...),
) -> dict:
    require_roles(user, "admin")
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Selecione um arquivo PDF")
    students = parse_pdf_students(file, db, class_id, source_group)
    created = []
    pending_password_hash = hash_password(secrets.token_urlsafe(32))
    for student in students:
        account = User(
            full_name=student["full_name"],
            email=f"aluno-pendente-{secrets.token_hex(12)}@aluno.ejrc.invalid",
            password_hash=pending_password_hash,
            role="student",
        )
        db.add(account)
        db.flush()
        row = Student(
            user_id=account.id,
            cpf=None,
            registration_number=student["registration_number"],
            class_id=student["class_id"],
        )
        db.add(row)
        created.append(row)
    commit_or_conflict(db)
    return {"created": len(created), "students": [student_json(db, row) for row in created]}


@app.post("/api/students/import-pdf/all", status_code=201)
def import_all_students_pdf(user: CurrentUser, db: Database, file: UploadFile = File(...)) -> dict:
    """Import every class group from a school roster PDF in one transaction."""
    require_roles(user, "admin")
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Selecione um arquivo PDF")

    groups, report_year = extract_pdf_student_groups(file)
    if not report_year:
        raise HTTPException(status_code=400, detail="Não consegui identificar o ano letivo no PDF")

    candidates: dict[str, list[dict]] = {}
    class_keys: set[tuple[int, str]] = set()
    for group_name, rows in groups.items():
        source_match = re.match(r"^\s*([1-3])\s*ANO\b.*-\s*([A-J])\s*$", group_name, re.IGNORECASE)
        if not source_match:
            raise HTTPException(status_code=400, detail=f"Não consegui identificar ano e turma no grupo: {group_name}")
        grade, section = int(source_match.group(1)), source_match.group(2).upper()
        class_keys.add((grade, section))
        for student in rows:
            registration = student["registration_number"].strip()
            candidates.setdefault(registration.casefold(), []).append({
                **student, "registration_number": registration, "grade_level": grade,
                "section": section, "source_group": group_name,
            })

    # A few school reports repeat transferred/remanejados in their old and
    # current groups. Keep the current enrollment (Matriculado) once.
    selected: list[dict] = []
    duplicate_count = 0
    errors: list[str] = []
    for registration, rows in candidates.items():
        names = {" ".join(row["full_name"].split()).casefold() for row in rows}
        if len(names) > 1:
            errors.append(f"Matrícula {rows[0]['registration_number']} aparece com nomes diferentes.")
            continue
        if len(rows) > 1:
            duplicate_count += len(rows) - 1
            active_rows = [row for row in rows if row.get("enrollment_status") == "matriculado"]
            rows = active_rows or rows
        selected.append(rows[0])
    if errors:
        raise HTTPException(status_code=400, detail={"message": "O PDF contém matrículas conflitantes; nada foi importado.", "errors": errors})

    # Resolve every destination and detect conflicts before creating anything.
    class_map = {
        (row.grade_level, row.section.upper()): row
        for row in db.scalars(select(SchoolClass).where(SchoolClass.academic_year == report_year)).all()
    }
    for grade, section in class_keys:
        school_class = class_map.get((grade, section))
        if school_class and not school_class.is_active:
            raise HTTPException(status_code=409, detail=f"A turma {grade}º ano {section} está desativada no ano {report_year}.")
        if not school_class:
            class_map.pop((grade, section), None)

    registrations = [row["registration_number"].casefold() for row in selected]
    existing_rows = db.execute(
        select(Student, User, SchoolClass)
        .join(User, User.id == Student.user_id)
        .join(SchoolClass, SchoolClass.id == Student.class_id)
        .where(func.lower(Student.registration_number).in_(registrations))
    ).all()
    existing = {student.registration_number.casefold(): (student, account, school_class)
                for student, account, school_class in existing_rows}
    skipped = 0
    reconcile_existing: list[tuple[Student, dict]] = []
    for item in selected:
        match = existing.get(item["registration_number"].casefold())
        if not match:
            continue
        student, account, school_class = match
        same_name = " ".join(account.full_name.split()).casefold() == " ".join(item["full_name"].split()).casefold()
        same_class = (school_class.grade_level == item["grade_level"]
                      and school_class.section.upper() == item["section"]
                      and school_class.academic_year == report_year)
        if not same_name:
            errors.append(f"Matrícula {item['registration_number']} já existe com outro nome ou turma.")
        else:
            skipped += 1
            if not same_class:
                student, _, _ = match
                grade_count = db.scalar(select(func.count()).select_from(Grade).where(Grade.student_id == student.id)) or 0
                if grade_count:
                    errors.append(f"Matrícula {item['registration_number']} está em outra turma e já possui notas; ajuste manualmente para preservar o histórico.")
                else:
                    reconcile_existing.append((student, item))
    if errors:
        raise HTTPException(status_code=409, detail={"message": "Há matrículas já cadastradas com dados diferentes; nada foi importado.", "errors": errors})

    classes_created = 0
    try:
        for grade, section in class_keys:
            if (grade, section) not in class_map:
                school_class = SchoolClass(
                    name=f"{grade}º Ano {section}", grade_level=grade, section=section,
                    academic_year=report_year, is_active=True,
                )
                db.add(school_class)
                db.flush()
                class_map[(grade, section)] = school_class
                classes_created += 1

        for student, item in reconcile_existing:
            student.class_id = class_map[(item["grade_level"], item["section"])].id

        pending_password_hash = hash_password(secrets.token_urlsafe(32))
        created = 0
        inactive = 0
        new_accounts: list[User] = []
        new_students: list[Student] = []
        for item in selected:
            if item["registration_number"].casefold() in existing:
                continue
            school_class = class_map[(item["grade_level"], item["section"])]
            account = User(
                id=uuid4(),
                full_name=item["full_name"].strip(),
            email=f"aluno-pendente-{secrets.token_hex(12)}@aluno.ejrc.invalid",
                password_hash=pending_password_hash, role="student",
            )
            is_active = item.get("enrollment_status") not in {"transferido", "remanejado"}
            new_accounts.append(account)
            new_students.append(Student(
                user_id=account.id, cpf=None,
                registration_number=item["registration_number"],
                class_id=school_class.id, is_active=is_active,
            ))
            created += 1
            inactive += int(not is_active)
        db.add_all(new_accounts)
        db.flush()
        db.add_all(new_students)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="A importação encontrou um cadastro duplicado; nenhuma alteração foi salva.") from exc
    except Exception:
        db.rollback()
        raise

    return {
        "created": created, "skipped_existing": skipped,
        "reassigned_existing": len(reconcile_existing),
        "duplicate_rows_merged": duplicate_count, "inactive": inactive,
        "classes_created": classes_created,
        "classes_total": len(class_keys), "groups": len(groups), "report_year": report_year,
    }


@app.patch("/api/students/{student_id}")
def update_student(student_id: UUID, payload: StudentPatch, user: CurrentUser, db: Database) -> dict:
    require_roles(user, "admin")
    row = db.get(Student, student_id)
    if not row: raise HTTPException(404, "Aluno não encontrado")
    values = payload.model_dump(exclude_unset=True)
    if "full_name" in values:
        account = db.get(User, row.user_id); account.full_name = values.pop("full_name").strip()
    if "cpf" in values:
        account = db.get(User, row.user_id)
        account.email = f"{values['cpf']}@aluno.ejrc.invalid"
        if row.cpf != values["cpf"]:
            account.password_hash = hash_password(values["cpf"][-4:])
    for key, value in values.items(): setattr(row, key, value.strip() if key == "registration_number" and value else value)
    if "is_active" in values: db.get(User, row.user_id).is_active = row.is_active
    commit_or_conflict(db)
    return student_json(db, row)


@app.get("/api/teachers")
def list_teachers(user: CurrentUser, db: Database) -> list[dict]:
    require_roles(user, "admin")
    return [teacher_json(db, row) for row in db.scalars(select(Teacher).order_by(Teacher.staff_number, Teacher.created_at)).all()]


@app.post("/api/teachers", status_code=201)
def create_teacher(payload: TeacherInput, user: CurrentUser, db: Database) -> dict:
    require_roles(user, "admin")
    if db.scalar(select(Student.id).where(Student.cpf == payload.cpf)):
        raise HTTPException(409, "Este CPF já está cadastrado como aluno")
    account = User(full_name=payload.full_name.strip(), email=f"{payload.cpf}@professor.ejrc.invalid", password_hash=hash_password(payload.cpf[-4:]), role="teacher")
    db.add(account); db.flush()
    row = Teacher(user_id=account.id, cpf=payload.cpf, staff_number=payload.staff_number.strip() or None if payload.staff_number else None)
    db.add(row)
    commit_or_conflict(db)
    return teacher_json(db, row)


@app.patch("/api/teachers/{teacher_id}")
def update_teacher(teacher_id: UUID, payload: TeacherPatch, user: CurrentUser, db: Database) -> dict:
    require_roles(user, "admin")
    row = db.get(Teacher, teacher_id)
    if not row: raise HTTPException(404, "Professor não encontrado")
    values = payload.model_dump(exclude_unset=True)
    if "full_name" in values:
        account = db.get(User, row.user_id); account.full_name = values.pop("full_name").strip()
    if "cpf" in values:
        cpf = values["cpf"]
        if db.scalar(select(Student.id).where(Student.cpf == cpf)):
            raise HTTPException(409, "Este CPF já está cadastrado como aluno")
        row.cpf = cpf
        db.get(User, row.user_id).email = f"{cpf}@professor.ejrc.invalid"
        values.pop("cpf")
    for key, value in values.items(): setattr(row, key, value.strip() if key == "staff_number" and value else value)
    if "is_active" in values: db.get(User, row.user_id).is_active = row.is_active
    commit_or_conflict(db)
    return teacher_json(db, row)


@app.get("/api/subjects")
def list_subjects(user: CurrentUser, db: Database) -> list[dict]:
    require_roles(user, "admin", "teacher")
    return [{"id": str(row.id), "name": row.name, "is_active": row.is_active} for row in db.scalars(select(Subject).where(Subject.is_active).order_by(Subject.name)).all()]


@app.get("/api/assignments")
def list_assignments(user: CurrentUser, db: Database) -> list[dict]:
    query = select(ClassSubject).order_by(ClassSubject.created_at)
    if user.role == "teacher": query = query.where(ClassSubject.id.in_(teacher_assignment_ids(db, user)))
    elif user.role == "student":
        student = db.scalar(select(Student).where(Student.user_id == user.id))
        query = query.where(ClassSubject.class_id == (student.class_id if student else None), ClassSubject.is_active)
    return [assignment_json(db, row) for row in db.scalars(query).all()]


@app.post("/api/assignments", status_code=201)
def create_assignment(payload: AssignmentInput, user: CurrentUser, db: Database) -> dict:
    require_roles(user, "admin")
    if not db.get(SchoolClass, payload.class_id): raise HTTPException(400, "Turma não encontrada")
    teacher = db.get(Teacher, payload.teacher_id)
    if not teacher or not teacher.is_active: raise HTTPException(400, "Selecione um professor ativo")
    if payload.subject_id:
        subject = db.get(Subject, payload.subject_id)
    elif payload.subject_name and payload.subject_name.strip():
        name = payload.subject_name.strip()
        subject = db.scalar(select(Subject).where(func.lower(Subject.name) == name.lower()))
        if not subject: subject = Subject(name=name); db.add(subject); db.flush()
    else:
        raise HTTPException(400, "Informe uma disciplina")
    if not subject or not subject.is_active: raise HTTPException(400, "Disciplina não encontrada")
    row = db.scalar(select(ClassSubject).where(ClassSubject.class_id == payload.class_id, ClassSubject.subject_id == subject.id))
    if row:
        row.teacher_id, row.is_active = teacher.id, True
    else:
        row = ClassSubject(class_id=payload.class_id, teacher_id=teacher.id, subject_id=subject.id); db.add(row)
    commit_or_conflict(db)
    return assignment_json(db, row)


@app.patch("/api/assignments/{assignment_id}")
def update_assignment(assignment_id: UUID, payload: AssignmentPatch, user: CurrentUser, db: Database) -> dict:
    require_roles(user, "admin")
    row = db.get(ClassSubject, assignment_id)
    if not row: raise HTTPException(404, "Associação não encontrada")
    for key, value in payload.model_dump(exclude_unset=True).items(): setattr(row, key, value)
    commit_or_conflict(db)
    return assignment_json(db, row)


@app.get("/api/grades")
def list_grades(user: CurrentUser, db: Database, class_subject_id: UUID | None = Query(default=None)) -> list[dict]:
    query = select(Grade).order_by(Grade.created_at.desc()).limit(500)
    if user.role == "student":
        student = db.scalar(select(Student).where(Student.user_id == user.id))
        query = query.where(Grade.student_id == (student.id if student else None))
    elif user.role == "teacher":
        assignment_ids = teacher_assignment_ids(db, user)
        query = query.where(Grade.class_subject_id.in_(assignment_ids))
    if class_subject_id: query = query.where(Grade.class_subject_id == class_subject_id)
    return [grade_json(db, row) for row in db.scalars(query).all()]


def validate_grade_scope(db: Session, payload: GradeInput | GradePatch, student_id: UUID, assignment_id: UUID) -> ClassSubject:
    student, assignment = db.get(Student, student_id), db.get(ClassSubject, assignment_id)
    if not student or not assignment or student.class_id != assignment.class_id:
        raise HTTPException(400, "O aluno não pertence à turma da disciplina")
    return assignment


@app.post("/api/grades", status_code=201)
def create_grade(payload: GradeInput, user: CurrentUser, db: Database) -> dict:
    require_roles(user, "admin", "teacher")
    assignment = validate_grade_scope(db, payload, payload.student_id, payload.class_subject_id)
    if user.role == "teacher" and assignment.id not in teacher_assignment_ids(db, user):
        raise HTTPException(403, "Você não está associado a esta disciplina")
    row = Grade(**payload.model_dump(), recorded_by=user.id)
    db.add(row); commit_or_conflict(db)
    return grade_json(db, row)


def editable_grade(db: Session, grade_id: UUID, user: User) -> Grade:
    row = db.get(Grade, grade_id)
    if not row: raise HTTPException(404, "Nota não encontrada")
    assignment = db.get(ClassSubject, row.class_subject_id)
    if user.role == "teacher" and assignment.id not in teacher_assignment_ids(db, user):
        raise HTTPException(403, "Você não está associado a esta disciplina")
    require_roles(user, "admin", "teacher")
    return row


@app.patch("/api/grades/{grade_id}")
def update_grade(grade_id: UUID, payload: GradePatch, user: CurrentUser, db: Database) -> dict:
    row = editable_grade(db, grade_id, user)
    for key, value in payload.model_dump(exclude_unset=True).items(): setattr(row, key, value)
    if row.term not in {"1º Bimestre", "2º Bimestre", "3º Bimestre", "4º Bimestre"}: raise HTTPException(400, "Período inválido")
    commit_or_conflict(db)
    return grade_json(db, row)


@app.delete("/api/grades/{grade_id}", status_code=204)
def delete_grade(grade_id: UUID, user: CurrentUser, db: Database) -> None:
    row = editable_grade(db, grade_id, user)
    db.delete(row); db.commit()


def exam_access(db: Session, exam_id: UUID, user: User) -> tuple[Exam, ClassSubject]:
    require_roles(user, "admin", "teacher")
    exam = db.scalar(select(Exam).options(load_only(
        Exam.id, Exam.title, Exam.class_subject_id, Exam.term, Exam.answer_key, Exam.created_by, Exam.created_at,
    )).where(Exam.id == exam_id))
    if not exam:
        raise HTTPException(404, "Prova não encontrada")
    assignment = db.get(ClassSubject, exam.class_subject_id)
    if not assignment or not assignment.is_active:
        raise HTTPException(404, "A disciplina desta prova não está ativa")
    if user.role == "teacher" and assignment.id not in teacher_assignment_ids(db, user):
        raise HTTPException(403, "Você não está associado a esta disciplina")
    return exam, assignment


def exam_json(db: Session, exam: Exam) -> dict:
    assignment = db.get(ClassSubject, exam.class_subject_id)
    sheet_count = db.scalar(select(func.count()).select_from(ExamSheet).where(ExamSheet.exam_id == exam.id)) or 0
    corrected_count = db.scalar(select(func.count()).select_from(ExamSheet).where(ExamSheet.exam_id == exam.id, ExamSheet.scanned_at.is_not(None))) or 0
    active_student_count = db.scalar(
        select(func.count()).select_from(Student)
        .join(User, User.id == Student.user_id)
        .where(Student.class_id == assignment.class_id, Student.is_active.is_(True), User.is_active.is_(True))
    ) if assignment else 0
    return {
        "id": str(exam.id), "title": exam.title, "term": exam.term,
        "question_count": len(exam.answer_key), "class_subject_id": str(exam.class_subject_id),
        "assignment": assignment_json(db, assignment) if assignment else None,
        "sheets": sheet_count, "corrected": corrected_count, "active_students": active_student_count or 0,
        "created_at": exam.created_at.isoformat() if exam.created_at else None,
    }


@app.get("/api/exams")
def list_exams(user: CurrentUser, db: Database) -> list[dict]:
    require_roles(user, "admin", "teacher")
    sheet_counts = (
        select(ExamSheet.exam_id.label("exam_id"), func.count(ExamSheet.id).label("sheets"),
               func.count(ExamSheet.id).filter(ExamSheet.scanned_at.is_not(None)).label("corrected"))
        .group_by(ExamSheet.exam_id).subquery()
    )
    active_student_counts = (
        select(Student.class_id.label("class_id"), func.count(Student.id).label("active_students"))
        .join(User, User.id == Student.user_id)
        .where(Student.is_active.is_(True), User.is_active.is_(True))
        .group_by(Student.class_id).subquery()
    )
    query = (
        select(
            Exam, ClassSubject, SchoolClass.name, Subject.name, Teacher.id, User.id, User.full_name,
            func.coalesce(sheet_counts.c.sheets, 0), func.coalesce(sheet_counts.c.corrected, 0),
            func.coalesce(active_student_counts.c.active_students, 0),
        )
        .join(ClassSubject, ClassSubject.id == Exam.class_subject_id)
        .join(SchoolClass, SchoolClass.id == ClassSubject.class_id)
        .join(Subject, Subject.id == ClassSubject.subject_id)
        .join(Teacher, Teacher.id == ClassSubject.teacher_id)
        .join(User, User.id == Teacher.user_id)
        .outerjoin(sheet_counts, sheet_counts.c.exam_id == Exam.id)
        .outerjoin(active_student_counts, active_student_counts.c.class_id == ClassSubject.class_id)
        .options(load_only(Exam.id, Exam.title, Exam.term, Exam.answer_key, Exam.class_subject_id, Exam.created_at))
        .order_by(Exam.created_at.desc())
    )
    if user.role == "teacher":
        query = query.where(Exam.class_subject_id.in_(teacher_assignment_ids(db, user)))
    rows = db.execute(query).all()
    return [{
        "id": str(exam.id), "title": exam.title, "term": exam.term,
        "question_count": len(exam.answer_key), "class_subject_id": str(exam.class_subject_id),
        "assignment": {
            "id": str(assignment.id), "class_id": str(assignment.class_id), "teacher_id": str(assignment.teacher_id),
            "subject_id": str(assignment.subject_id), "is_active": assignment.is_active,
            "class": {"name": class_name}, "subject": {"name": subject_name},
            "teacher": {"id": str(teacher_id), "profile_id": str(profile_id), "profile": {"full_name": teacher_name}},
        },
        "sheets": sheets, "corrected": corrected, "active_students": active_students,
        "created_at": exam.created_at.isoformat() if exam.created_at else None,
    } for exam, assignment, class_name, subject_name, teacher_id, profile_id, teacher_name, sheets, corrected, active_students in rows]


@app.post("/api/exams", status_code=201)
def create_exam(
    user: CurrentUser,
    db: Database,
    title: str = Form(...),
    class_subject_id: UUID = Form(...),
    term: str = Form(...),
    answer_key: str = Form(...),
    file: UploadFile = File(...),
) -> dict:
    require_roles(user, "admin", "teacher")
    if not title.strip():
        raise HTTPException(400, "Informe o nome da avaliação")
    assignment = db.get(ClassSubject, class_subject_id)
    if not assignment or not assignment.is_active:
        raise HTTPException(400, "Selecione uma turma e disciplina ativa")
    if user.role == "teacher" and assignment.id not in teacher_assignment_ids(db, user):
        raise HTTPException(403, "Você não está associado a esta disciplina")
    if term not in {"1º Bimestre", "2º Bimestre", "3º Bimestre", "4º Bimestre"}:
        raise HTTPException(400, "Selecione um bimestre válido")
    duplicate = db.scalar(select(Exam.id).where(
        Exam.class_subject_id == assignment.id,
        Exam.term == term,
        func.lower(Exam.title) == title.strip().lower(),
    ))
    if duplicate:
        raise HTTPException(409, "Já existe uma prova com esse nome para esta turma, disciplina e bimestre")
    try:
        key = json.loads(answer_key)
    except json.JSONDecodeError as exc:
        raise HTTPException(400, "Gabarito inválido. Informe as alternativas separadas por vírgula.") from exc
    if not isinstance(key, list) or not 1 <= len(key) <= 20 or any(not isinstance(value, str) or value.strip().upper() not in {"A", "B", "C", "D", "E"} for value in key):
        raise HTTPException(400, "Use de 1 a 20 respostas, cada uma entre A, B, C, D e E.")
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(400, "Envie a prova em arquivo PDF")
    pdf_bytes = file.file.read()
    if len(pdf_bytes) > 20 * 1024 * 1024:
        raise HTTPException(413, "O PDF da prova deve ter no máximo 20 MB")
    try:
        from pypdf import PdfReader
        pdf_reader = PdfReader(BytesIO(pdf_bytes))
        if not pdf_reader.pages:
            raise ValueError("PDF sem páginas")
    except Exception as exc:
        raise HTTPException(400, "O arquivo enviado não é um PDF válido") from exc
    exam = Exam(
        title=title.strip()[:100], class_subject_id=assignment.id,
        term=term, answer_key=[value.strip().upper() for value in key],
        exam_pdf=pdf_bytes, created_by=user.id,
    )
    db.add(exam)
    db.commit()
    return exam_json(db, exam)


@app.get("/api/exams/{exam_id}/pdf")
def download_exam_pdf(exam_id: UUID, user: CurrentUser, db: Database) -> Response:
    exam, _ = exam_access(db, exam_id, user)
    pdf = db.scalar(select(Exam.exam_pdf).where(Exam.id == exam.id))
    return Response(content=pdf, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="prova-{exam.id}.pdf"'})


@app.get("/api/exams/{exam_id}/sheets.pdf")
def download_exam_sheets(exam_id: UUID, user: CurrentUser, db: Database) -> Response:
    exam, assignment = exam_access(db, exam_id, user)
    if len(exam.answer_key) > 20:
        raise HTTPException(400, "Esta prova antiga tem mais de 20 questões. Cadastre uma nova prova com até 20 questões para gerar cartões.")
    class_row = db.get(SchoolClass, assignment.class_id)
    subject = db.get(Subject, assignment.subject_id)
    active_students = db.execute(
        select(Student, User.full_name)
        .join(User, User.id == Student.user_id)
        .where(Student.class_id == assignment.class_id, Student.is_active.is_(True), User.is_active.is_(True))
        .order_by(Student.registration_number)
    ).all()
    if not active_students:
        class_name = class_row.name if class_row else "selecionada"
        raise HTTPException(400, f"Não há alunos ativos na turma {class_name}. Cadastre ou importe os alunos antes de gerar as folhas com QR.")
    if len(active_students) > 300:
        raise HTTPException(400, "A turma excede o limite de 300 folhas por arquivo")
    existing_sheets = {
        sheet.student_id: sheet
        for sheet in db.scalars(select(ExamSheet).where(ExamSheet.exam_id == exam.id)).all()
    }
    sheets: list[tuple[ExamSheet, Student, str]] = []
    for student, full_name in active_students:
        sheet = existing_sheets.get(student.id)
        if not sheet:
            sheet = ExamSheet(exam_id=exam.id, student_id=student.id, token=secrets.token_urlsafe(32))
            db.add(sheet)
            db.flush()
        sheets.append((sheet, student, full_name))
    db.commit()
    pdf = make_answer_sheet_pdf(exam, class_row.name if class_row else "Turma", subject.name if subject else "Disciplina", sheets)
    return Response(content=pdf, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="folhas-{exam.id}.pdf"'})


@app.post("/api/exams/{exam_id}/scan")
def scan_exam_sheets(exam_id: UUID, user: CurrentUser, db: Database, files: list[UploadFile] = File(...)) -> dict:
    exam, assignment = exam_access(db, exam_id, user)
    if not files or len(files) > 30:
        raise HTTPException(400, "Envie de 1 a 30 arquivos digitalizados")
    corrected: list[dict] = []
    errors: list[dict] = []
    seen_tokens: set[str] = set()
    total_bytes = 0
    for upload in files:
        filename = upload.filename or "folha"
        data = upload.file.read()
        total_bytes += len(data)
        if len(data) > 20 * 1024 * 1024 or total_bytes > 60 * 1024 * 1024:
            errors.append({"file": filename, "error": "Limite de 20 MB por arquivo e 60 MB por envio."})
            continue
        if not filename.lower().endswith((".pdf", ".png", ".jpg", ".jpeg", ".webp")):
            errors.append({"file": filename, "error": "Envie um PDF ou imagem JPG, PNG ou WEBP."})
            continue
        try:
            scanned = read_uploaded_sheets(filename, data, len(exam.answer_key))
        except Exception as exc:
            errors.append({"file": filename, "error": str(exc)})
            continue
        if not scanned:
            errors.append({"file": filename, "error": "Não encontrei folhas EJRC com QR legível neste arquivo."})
            continue
        for token, answers in scanned:
            if token in seen_tokens:
                continue
            seen_tokens.add(token)
            sheet = db.scalar(select(ExamSheet).where(ExamSheet.token == token, ExamSheet.exam_id == exam.id))
            if not sheet:
                errors.append({"file": filename, "error": "O QR lido não pertence a esta prova."})
                continue
            student = db.get(Student, sheet.student_id)
            student_user = db.get(User, student.user_id) if student else None
            if not student or not student_user or not student.is_active:
                errors.append({"file": filename, "error": "O aluno desta folha está inativo ou não existe."})
                continue
            correct = sum(answer == key for answer, key in zip(answers, exam.answer_key))
            score = round((correct / len(exam.answer_key)) * 10, 2)
            grade = db.scalar(select(Grade).where(
                Grade.student_id == student.id,
                Grade.class_subject_id == assignment.id,
                Grade.term == exam.term,
                Grade.evaluation_name == exam.title,
            ))
            if grade:
                grade.score = score
                grade.recorded_by = user.id
                grade.updated_at = datetime.now(timezone.utc)
            else:
                grade = Grade(
                    student_id=student.id, class_subject_id=assignment.id,
                    evaluation_name=exam.title, term=exam.term, score=score,
                    recorded_by=user.id,
                )
                db.add(grade)
            sheet.answers = answers
            sheet.correct_count = correct
            sheet.score = score
            sheet.scanned_at = datetime.now(timezone.utc)
            corrected.append({
                "student": student_user.full_name, "registration_number": student.registration_number,
                "correct": correct, "total": len(exam.answer_key), "score": score,
                "status": "corrected",
            })
    db.commit()
    return {"corrected": corrected, "errors": errors}
