from __future__ import annotations

import base64
from io import BytesIO
from math import ceil
from collections.abc import Iterator

import cv2
import numpy as np
import qrcode
from pypdfium2 import PdfDocument
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas


PAGE_W, PAGE_H = A4
SCALE = 2
MARKER_SIZE = 14
MARKER_CENTERS = (
    (25, PAGE_H - 25),
    (PAGE_W - 25, PAGE_H - 25),
    (25, 25),
    (PAGE_W - 25, 25),
)
ANSWERS_PER_COLUMN = 30
CHOICES = ("A", "B", "C", "D", "E")


def answer_position(question_index: int, question_count: int) -> tuple[float, list[float]]:
    columns = 1 if question_count <= ANSWERS_PER_COLUMN else 2
    rows_per_column = ceil(question_count / columns)
    column = min(question_index // rows_per_column, columns - 1)
    row = question_index % rows_per_column
    column_x = 38 if column == 0 else 310
    y = PAGE_H - 188 - row * 18
    first_bubble_x = column_x + 72
    return y, [first_bubble_x + choice_index * 27 for choice_index in range(5)]


def _compact_id(value) -> str:
    raw = getattr(value, "bytes", None)
    if raw is None:
        raw = bytes.fromhex(str(value).replace("-", ""))
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _draw_answer_sheet(page, exam, class_name: str, subject_name: str, sheet, student, student_name: str) -> None:
    page.setFillColorRGB(0.08, 0.1, 0.19)
    page.setFont("Helvetica-Bold", 16)
    page.drawString(40, PAGE_H - 55, "EJRC · FOLHA DE RESPOSTAS")
    page.setFont("Helvetica-Bold", 12)
    page.drawString(40, PAGE_H - 82, exam.title[:64])
    page.setFont("Helvetica", 9)
    page.drawString(40, PAGE_H - 102, f"Aluno: {student_name[:58]}")
    page.drawString(40, PAGE_H - 117, f"Matrícula: {student.registration_number}   Turma: {class_name}   Disciplina: {subject_name}")
    page.drawString(40, PAGE_H - 132, "Preencha completamente apenas uma bolha por questão. Use caneta azul ou preta.")

    qr = qrcode.QRCode(version=None, error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=8, border=3)
    qr.add_data(f"EJRC3:{sheet.token}:{_compact_id(exam.id)}:{_compact_id(student.id)}")
    qr.make(fit=True)
    qr_image = BytesIO()
    qr.make_image(fill_color="black", back_color="white").save(qr_image, format="PNG")
    qr_image.seek(0)
    qr_size = 96
    page.drawImage(ImageReader(qr_image), PAGE_W - 130, PAGE_H - 145, width=qr_size, height=qr_size, mask="auto")

    columns = 1 if len(exam.answer_key) <= ANSWERS_PER_COLUMN else 2
    rows_per_column = ceil(len(exam.answer_key) / columns)
    for column in range(columns):
        column_x = 38 if column == 0 else 310
        page.setFont("Helvetica-Bold", 8)
        for index, choice in enumerate(CHOICES):
            page.drawCentredString(column_x + 72 + index * 27, PAGE_H - 171, choice)
        for row_index in range(rows_per_column):
            question_index = column * rows_per_column + row_index
            if question_index >= len(exam.answer_key):
                continue
            y, bubble_xs = answer_position(question_index, len(exam.answer_key))
            page.setFillColorRGB(0.08, 0.1, 0.19)
            page.setFont("Helvetica-Bold", 8)
            page.drawRightString(column_x + 56, y - 2.5, f"{question_index + 1}.")
            page.setLineWidth(0.8)
            page.setStrokeColorRGB(0.15, 0.17, 0.24)
            for x in bubble_xs:
                page.circle(x, y, 5.2, stroke=1, fill=0)

    page.setFont("Helvetica", 7)
    page.setFillColorRGB(0.4, 0.43, 0.5)
    page.drawCentredString(PAGE_W / 2, 30, "Não dobre nem cubra os quadrados de referência nos cantos.")
    page.setFillColorRGB(0, 0, 0)
    for center_x, center_y in MARKER_CENTERS:
        page.rect(center_x - MARKER_SIZE / 2, center_y - MARKER_SIZE / 2, MARKER_SIZE, MARKER_SIZE, stroke=0, fill=1)

def make_answer_sheet_pdf(exam, class_name: str, subject_name: str, students: list[tuple[object, object, str]]) -> bytes:
    output = BytesIO()
    page = canvas.Canvas(output, pagesize=A4, pageCompression=1)
    page.setTitle(f"Folhas de resposta — {exam.title}")

    # Four A4-proportioned cards fit in a 2x2 grid on each portrait A4 page.
    scale = 0.5
    card_width, card_height = PAGE_W / 2, PAGE_H / 2
    for offset in range(0, len(students), 4):
        for slot, (sheet, student, student_name) in enumerate(students[offset:offset + 4]):
            column, row = slot % 2, 1 - slot // 2
            page.saveState()
            page.translate(column * card_width, row * card_height)
            page.scale(scale, scale)
            _draw_answer_sheet(page, exam, class_name, subject_name, sheet, student, student_name)
            page.restoreState()
        page.saveState()
        page.setStrokeColorRGB(0.65, 0.65, 0.68)
        page.setDash(3, 3)
        page.setLineWidth(0.5)
        page.line(card_width, 12, card_width, PAGE_H - 12)
        page.line(12, card_height, PAGE_W - 12, card_height)
        page.restoreState()
        page.showPage()

    page.save()
    return output.getvalue()


def _image_pages(filename: str, data: bytes) -> Iterator[np.ndarray]:
    if filename.lower().endswith(".pdf"):
        document = PdfDocument(data)
        try:
            for page_number in range(len(document)):
                bitmap = document[page_number].render(scale=2.0)
                image = bitmap.to_numpy()
                if image.ndim == 3 and image.shape[2] == 4:
                    image = cv2.cvtColor(image, cv2.COLOR_RGBA2BGR)
                elif image.ndim == 3:
                    image = cv2.cvtColor(image, cv2.COLOR_RGB2BGR)
                yield image
        finally:
            document.close()
        return

    encoded = np.frombuffer(data, dtype=np.uint8)
    image = cv2.imdecode(encoded, cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("Arquivo de imagem inválido")
    yield image


def _marker_warp(image: np.ndarray) -> np.ndarray:
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    _, binary = cv2.threshold(blurred, 100, 255, cv2.THRESH_BINARY_INV)
    contours, _ = cv2.findContours(binary, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    height, width = gray.shape[:2]
    page_area = float(width * height)
    candidates: list[tuple[np.ndarray, float, float, float]] = []
    for contour in contours:
        area = cv2.contourArea(contour)
        if area < page_area * 0.00002 or area > page_area * 0.002:
            continue
        perimeter = cv2.arcLength(contour, True)
        polygon = cv2.approxPolyDP(contour, 0.045 * perimeter, True)
        if len(polygon) != 4 or not cv2.isContourConvex(polygon):
            continue
        rect = cv2.minAreaRect(contour)
        rect_w, rect_h = rect[1]
        if min(rect_w, rect_h) <= 0 or min(rect_w, rect_h) / max(rect_w, rect_h) < 0.72:
            continue
        moments = cv2.moments(contour)
        if not moments["m00"]:
            continue
        cx, cy = moments["m10"] / moments["m00"], moments["m01"] / moments["m00"]
        candidates.append((np.array([cx, cy], dtype=np.float32), area, rect_w, rect_h))

    if len(candidates) < 4:
        raise ValueError("Não encontrei os quatro marcadores da folha. Envie a folha inteira, sem cortes.")

    expected = [
        np.array([0.04 * width, 0.03 * height], dtype=np.float32),
        np.array([0.96 * width, 0.03 * height], dtype=np.float32),
        np.array([0.04 * width, 0.97 * height], dtype=np.float32),
        np.array([0.96 * width, 0.97 * height], dtype=np.float32),
    ]
    selected: list[np.ndarray] = []
    used: set[int] = set()
    for target in expected:
        ranked = sorted(
            ((float(np.linalg.norm(candidate[0] - target)), index, candidate) for index, candidate in enumerate(candidates) if index not in used),
            key=lambda item: item[0],
        )
        if not ranked or ranked[0][0] > max(width, height) * 0.22:
            raise ValueError("Não encontrei os quatro marcadores da folha. Envie a folha inteira, sem cortes.")
        _, index, candidate = ranked[0]
        selected.append(candidate[0])
        used.add(index)

    target = np.array(
        [
            [MARKER_CENTERS[0][0] * SCALE, (PAGE_H - MARKER_CENTERS[0][1]) * SCALE],
            [MARKER_CENTERS[1][0] * SCALE, (PAGE_H - MARKER_CENTERS[1][1]) * SCALE],
            [MARKER_CENTERS[2][0] * SCALE, (PAGE_H - MARKER_CENTERS[2][1]) * SCALE],
            [MARKER_CENTERS[3][0] * SCALE, (PAGE_H - MARKER_CENTERS[3][1]) * SCALE],
        ],
        dtype=np.float32,
    )
    transform = cv2.getPerspectiveTransform(np.array(selected, dtype=np.float32), target)
    return cv2.warpPerspective(image, transform, (round(PAGE_W * SCALE), round(PAGE_H * SCALE)))


def _decode_qr(image: np.ndarray) -> tuple[str, np.ndarray | None]:
    detector = cv2.QRCodeDetector()
    height, width = image.shape[:2]
    regions = [(image[:round(height * 0.28), round(width * 0.55):], (round(width * 0.55), 0)), (image, (0, 0))]
    for region, (offset_x, offset_y) in regions:
        for scale in (1, 1.5, 2, 3):
            candidate = region if scale == 1 else cv2.resize(
                region,
                (round(region.shape[1] * scale), round(region.shape[0] * scale)),
                interpolation=cv2.INTER_CUBIC,
            )
            try:
                decoded, points, _ = detector.detectAndDecode(candidate)
            except cv2.error:
                continue
            if decoded:
                if points is not None:
                    points = points / scale + np.array([offset_x, offset_y], dtype=np.float32)
                return decoded, points
    return "", None


def _decode_qrs(image: np.ndarray) -> list[tuple[str, np.ndarray]]:
    detector = cv2.QRCodeDetector()
    for scale in (1, 1.5, 2, 3):
        candidate = image if scale == 1 else cv2.resize(
            image,
            (round(image.shape[1] * scale), round(image.shape[0] * scale)),
            interpolation=cv2.INTER_CUBIC,
        )
        try:
            found, decoded, points, _ = detector.detectAndDecodeMulti(candidate)
        except cv2.error:
            continue
        if found and points is not None:
            results = [
                (value, np.asarray(polygon, dtype=np.float32) / scale)
                for value, polygon in zip(decoded, points)
                if value.startswith(("EJRC1:", "EJRC2:", "EJRC3:", "EREM1:", "EREM2:", "EREM3:"))
            ]
            if results:
                return results
    return []


def _sheet_token(qr_data: str) -> str:
    parts = qr_data.split(":")
    if len(parts) == 2 and parts[0] in {"EJRC1", "EREM1"} and parts[1]:
        return parts[1]
    if len(parts) == 4 and parts[0] in {"EJRC2", "EJRC3", "EREM2", "EREM3"} and all(parts[1:]):
        return parts[1]
    return ""


def _cluster_centers(values: list[float], max_gap: float) -> list[list[float]]:
    groups: list[list[float]] = []
    for value in sorted(values):
        if not groups or value - groups[-1][-1] > max_gap:
            groups.append([value])
        else:
            groups[-1].append(value)
    return groups


def _read_answers_from_bubbles(
    image: np.ndarray, question_count: int, *, legacy_calibration: bool = False
) -> list[str | None] | None:
    """Detect the printed bubble grid to compensate for scans that crop page margins."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
    height, width = gray.shape[:2]
    expected_rows = min(question_count, ANSWERS_PER_COLUMN)
    expected_columns = 5 if question_count <= ANSWERS_PER_COLUMN else 10
    row_spacing = height * 18 / PAGE_H
    circles = cv2.HoughCircles(
        gray,
        cv2.HOUGH_GRADIENT,
        dp=1,
        minDist=max(6, row_spacing * 0.68),
        param1=80,
        param2=10,
        minRadius=max(3, round(height * 0.0055)),
        maxRadius=max(7, round(height * 0.014)),
    )
    if circles is None:
        return None
    # Ignore headings and QR code. The answer grid occupies the left half for
    # one-column sheets, and extends lower as the number of questions grows.
    grid_right = width * (0.92 if legacy_calibration or expected_columns == 10 else 0.55)
    grid_bottom = height * (0.88 if legacy_calibration else min(0.9, 0.55 + max(0, expected_rows - 10) * 0.012))
    candidates = [
        (float(x), float(y), float(radius))
        for x, y, radius in circles[0]
        if width * 0.08 < x < grid_right and (height * (0.17 if legacy_calibration else 0.22)) < y < grid_bottom
    ]
    if len(candidates) < question_count * 4:
        return None

    x_groups = _cluster_centers(
        [point[0] for point in candidates], max(5, width * (0.035 if legacy_calibration else 0.025))
    )
    x_groups = [group for group in x_groups if len(group) >= expected_rows * 0.5]
    if len(x_groups) < expected_columns:
        return None
    x_groups = sorted(sorted(x_groups, key=len, reverse=True)[:expected_columns], key=lambda group: sum(group) / len(group))
    x_centers = [sum(group) / len(group) for group in x_groups]

    row_candidates = [point for point in candidates if min(abs(point[0] - center) for center in x_centers) <= max(4, width * 0.012)]
    y_tolerance = max(4, height * (0.009 if legacy_calibration else 0.007))
    y_groups = _cluster_centers([point[1] for point in row_candidates], y_tolerance)
    y_groups = [group for group in y_groups if len(group) >= expected_columns * 0.55]
    if len(y_groups) < expected_rows:
        return None
    y_groups = sorted(sorted(y_groups, key=len, reverse=True)[:expected_rows], key=lambda group: sum(group) / len(group))
    y_centers = [sum(group) / len(group) for group in y_groups]

    expected_xs: list[float] = []
    for column in range(expected_columns // 5):
        for choice_index in range(5):
            question_index = min(column * ANSWERS_PER_COLUMN, question_count - 1)
            _, positions = answer_position(question_index, question_count)
            expected_xs.append(positions[choice_index] * SCALE)
    observed_xs = x_centers
    if len(expected_xs) != len(observed_xs):
        return None
    x_scale, x_offset = np.polyfit(np.array(expected_xs), np.array(observed_xs), 1)

    expected_ys = np.array([(PAGE_H - answer_position(row, question_count)[0]) * SCALE for row in range(expected_rows)])
    y_scale, y_offset = np.polyfit(expected_ys, np.array(y_centers), 1)
    if not 0.4 <= x_scale <= 1.8 or not 0.4 <= y_scale <= 1.8:
        return None

    answers: list[str | None] = []
    for question_index in range(question_count):
        row, choice_xs = answer_position(question_index, question_count)
        expected_y = (PAGE_H - row) * SCALE
        y_index = min(range(len(expected_ys)), key=lambda index: abs(expected_ys[index] - expected_y))
        source_y = int(round(y_centers[y_index]))
        column = min(question_index // expected_rows, len(x_centers) // 5 - 1)
        ratios: list[float] = []
        for choice_index, expected_x in enumerate(choice_xs):
            x_index = column * 5 + choice_index
            source_x = int(round(x_centers[x_index]))
            nearby = [point[2] for point in row_candidates if abs(point[0] - source_x) <= max(4, width * 0.012) and abs(point[1] - source_y) <= y_tolerance]
            radius = int(round(float(np.median(nearby)))) if nearby else max(3, round(height * 0.008))
            mask = np.zeros(gray.shape, dtype=np.uint8)
            cv2.circle(mask, (source_x, source_y), max(2, round(radius * 0.62)), 255, -1)
            pixels = gray[mask > 0]
            dark_ratio = float(np.count_nonzero(pixels < 170)) / max(1, pixels.size)
            ratios.append(dark_ratio)
        strongest = max(ratios, default=0.0)
        marked = (
            [CHOICES[index] for index, ratio in enumerate(ratios) if ratio >= 0.22]
            if legacy_calibration
            else [
                CHOICES[index]
                for index, ratio in enumerate(ratios)
                if ratio >= 0.38 and ratio >= strongest * 0.75
            ]
        )
        if len(marked) > 1:
            raise ValueError(f"Há mais de uma alternativa marcada na questão {question_index + 1}.")
        answers.append(marked[0] if marked else None)
    return answers if any(answers) else None


def read_answer_sheet(image: np.ndarray, question_count: int) -> tuple[str, list[str | None]]:
    expected_width, expected_height = round(PAGE_W * SCALE), round(PAGE_H * SCALE)
    normalized = None
    token_data = ""

    # Prefer the perspective correction only when its QR remains decodable.
    # Slight interpolation of an already upright PDF can blur the QR edges, so
    # an unwarped A4 render is a better read source in that common case.
    try:
        warped = _marker_warp(image)
        warped_qr, _ = _decode_qr(warped)
        if _sheet_token(warped_qr):
            normalized, token_data = warped, warped_qr
    except ValueError:
        pass

    if normalized is None:
        if image.shape[1] / image.shape[0] > 1:
            image = cv2.rotate(image, cv2.ROTATE_90_CLOCKWISE)
        normalized = cv2.resize(image, (expected_width, expected_height), interpolation=cv2.INTER_CUBIC)
        token_data, points = _decode_qr(normalized)
        if points is not None:
            qr_center = points[0].mean(axis=0)
            if qr_center[0] < normalized.shape[1] / 2 and qr_center[1] > normalized.shape[0] / 2:
                normalized = cv2.rotate(normalized, cv2.ROTATE_180)
            elif qr_center[0] < normalized.shape[1] / 2:
                normalized = cv2.rotate(normalized, cv2.ROTATE_90_COUNTERCLOCKWISE)
            elif qr_center[1] > normalized.shape[0] / 2:
                normalized = cv2.rotate(normalized, cv2.ROTATE_90_CLOCKWISE)
            token_data, _ = _decode_qr(normalized)

    sheet_token = _sheet_token(token_data)
    if not sheet_token:
        raise ValueError("Não consegui ler o QR. Envie uma digitalização nítida da folha inteira.")

    gray = cv2.cvtColor(normalized, cv2.COLOR_BGR2GRAY)
    answers = []
    ambiguities: list[int] = []
    for question_index in range(question_count):
        y, bubble_xs = answer_position(question_index, question_count)
        pixel_y = round((PAGE_H - y) * SCALE)
        filled: list[str] = []
        for choice, x in zip(CHOICES, bubble_xs):
            pixel_x = round(x * SCALE)
            mask = np.zeros(gray.shape, dtype=np.uint8)
            cv2.circle(mask, (pixel_x, pixel_y), round(3.1 * SCALE), 255, -1)
            pixels = gray[mask > 0]
            dark_ratio = float(np.count_nonzero(pixels < 170)) / max(1, pixels.size)
            if dark_ratio >= 0.22:
                filled.append(choice)
        if len(filled) > 1:
            ambiguities.append(question_index + 1)
            answers.append(None)
        else:
            answers.append(filled[0] if filled else None)

    if ambiguities:
        # The fixed template can report neighboring circles as filled on
        # perspective photos. Try the detected grid only to resolve those
        # ambiguous rows; keep the template path for clean scans/PDFs.
        try:
            detected_answers = _read_answers_from_bubbles(image, question_count)
        except ValueError:
            detected_answers = None
        if detected_answers is not None:
            return sheet_token, detected_answers
        numbers = ", ".join(str(number) for number in ambiguities[:10])
        raise ValueError(f"Há mais de uma alternativa marcada nas questões: {numbers}.")
    if any(answer is None for answer in answers):
        # Older cropped camera photos can fit the printed template well enough
        # for the broad grid detector, while the strict detector rejects them.
        try:
            legacy_answers = _read_answers_from_bubbles(image, question_count, legacy_calibration=True)
        except ValueError:
            legacy_answers = None
        if legacy_answers is not None and sum(answer is not None for answer in legacy_answers) > sum(
            answer is not None for answer in answers
        ):
            return sheet_token, legacy_answers
    if not any(answers):
        raise ValueError("Não encontrei marcações nas respostas. Confira se a folha foi preenchida e está nítida.")
    return sheet_token, answers


def read_uploaded_sheets(filename: str, data: bytes, question_count: int) -> list[tuple[str, list[str | None]]]:
    pages = _image_pages(filename, data)
    results = []
    errors: list[str] = []
    for page_number, image in enumerate(pages, start=1):
        if question_count <= 20 and image.shape[0] > image.shape[1] * 1.15:
            middle_x, middle_y = image.shape[1] // 2, image.shape[0] // 2
            quadrants = (
                image[:middle_y, :middle_x], image[:middle_y, middle_x:],
                image[middle_y:, :middle_x], image[middle_y:, middle_x:],
            )
            quadrant_codes = [_decode_qr(card)[0] for card in quadrants]
            filled_slots = [index for index, code in enumerate(quadrant_codes) if code.startswith(("EJRC3:", "EREM3:"))]
            if filled_slots:
                # A cut-out card has its own four corner markers. If the full
                # image has them, scan it as one card; otherwise split the A4.
                is_single_card = False
                if len(filled_slots) == 1:
                    try:
                        _marker_warp(image)
                        is_single_card = True
                    except ValueError:
                        pass
                if is_single_card:
                    try:
                        results.append(read_answer_sheet(image, question_count))
                    except ValueError as exc:
                        errors.append(f"Página {page_number}: {exc}")
                else:
                    for index in filled_slots:
                        try:
                            results.append(read_answer_sheet(quadrants[index], question_count))
                        except ValueError as exc:
                            errors.append(f"Página {page_number}, cartão {index + 1}: {exc}")
                continue
        if image.shape[1] > image.shape[0] * 1.15:
            split_at = image.shape[1] // 2
            cards = (image[:, :split_at], image[:, split_at:])
            card_codes = [_decode_qr(card)[0] for card in cards]
            if any(code.startswith(("EJRC2:", "EREM2:")) for code in card_codes):
                for index, (card, code) in enumerate(zip(cards, card_codes), start=1):
                    if not _sheet_token(code):
                        continue
                    try:
                        results.append(read_answer_sheet(card, question_count))
                    except ValueError as exc:
                        errors.append(f"Página {page_number}, cartão {index}: {exc}")
                continue
            if filename.lower().endswith(".pdf") and not any(_sheet_token(code) for code in card_codes):
                whole_page_code, _ = _decode_qr(image)
                if not _sheet_token(whole_page_code):
                    continue
        if filename.lower().endswith(".pdf"):
            qr_data, _ = _decode_qr(image)
            if not _sheet_token(qr_data):
                continue
            try:
                results.append(read_answer_sheet(image, question_count))
            except ValueError as exc:
                errors.append(f"Página {page_number}: {exc}")
            continue
        qr_codes = _decode_qrs(image)
        if len(qr_codes) >= 2:
            centers = [polygon.mean(axis=0) for _, polygon in qr_codes]
            x_spread = max(point[0] for point in centers) - min(point[0] for point in centers)
            y_spread = max(point[1] for point in centers) - min(point[1] for point in centers)
            axis = 0 if x_spread >= y_spread else 1
            ordered = sorted(zip(qr_codes, centers), key=lambda item: item[1][axis])
            limit = image.shape[1] if axis == 0 else image.shape[0]
            boundaries = [0] + [round((left[1][axis] + right[1][axis]) / 2) for left, right in zip(ordered, ordered[1:])] + [limit]
            for index in range(len(ordered)):
                if axis == 0:
                    card = image[:, boundaries[index]:boundaries[index + 1]]
                else:
                    card = image[boundaries[index]:boundaries[index + 1], :]
                try:
                    results.append(read_answer_sheet(card, question_count))
                except ValueError as exc:
                    errors.append(f"Página {page_number}, cartão {index + 1}: {exc}")
            continue
        try:
            results.append(read_answer_sheet(image, question_count))
        except ValueError as exc:
            errors.append(f"Página {page_number}: {exc}")
            # Pages from the attached exam PDF have no answer-sheet QR; skip those pages.
            continue
    if not results and errors:
        raise ValueError(errors[0])
    return results
