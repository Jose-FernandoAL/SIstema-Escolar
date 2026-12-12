import { useCallback, useEffect, useRef, useState } from 'react';
import { Activity, BookOpen, Download, FileUp, GraduationCap, LayoutDashboard, LogOut, Menu, Plus, Radio, ScanLine, School, Settings, Shield, Users, X } from 'lucide-react';
import { api, hasSession } from './api';
import { fetchSealedRealtimeEvents, realtimeClient } from './realtime';
import './App.css';

const roleName={admin:'Secretaria',teacher:'Professor',student:'Aluno'};
const pages=[['overview','Visão geral',LayoutDashboard,['admin','teacher','student']],['realtime','Atualizações ao vivo',Radio,['admin','teacher','student']],['classes','Turmas',School,['admin']],['students','Alunos',GraduationCap,['admin','teacher']],['teachers','Professores',Users,['admin']],['assignments','Disciplinas',BookOpen,['admin']],['exam-correction','Corretor de provas',ScanLine,['admin','teacher']],['grades','Notas',Activity,['admin','teacher','student']],['settings','Perfil e segurança',Settings,['admin']]];

export default function App(){
  const[profile,setProfile]=useState(null),[loading,setLoading]=useState(hasSession()),[page,setPage]=useState('overview'),[loginError,setLoginError]=useState('');
  useEffect(()=>{if(!hasSession())return;let active=true;api.me().then(user=>{if(active)setProfile(user);}).catch(error=>{api.logout();if(active)setLoginError(error.message);}).finally(()=>{if(active)setLoading(false);});return()=>{active=false;};},[]);
  function onLogin(user){setProfile(user);setPage('overview');setLoginError('');}
  function onLogout(){api.logout();setProfile(null);setPage('overview');}
  if(loading)return <div className="loading"><i/>Carregando acesso…</div>;
  if(!profile)return <Login error={loginError} onLogin={onLogin}/>;
  return <Dashboard profile={profile} page={page} setPage={setPage} onLogout={onLogout}/>;
}

function Brand(){return <div className="brand"><div className="brand-icon">J</div><div><b>EJRC</b><small>GESTÃO ESCOLAR</small></div></div>;}
function Login({error,onLogin}){const[email,setEmail]=useState(''),[password,setPassword]=useState(''),[busy,setBusy]=useState(false),[message,setMessage]=useState(error);async function submit(e){e.preventDefault();setBusy(true);setMessage('');try{onLogin(await api.login(email.trim(),password));}catch(err){setMessage(err.message);}finally{setBusy(false);}}return <main className="login-layout"><section className="login-art"><Brand/><div><span className="eyebrow">GESTÃO ESCOLAR</span><h1>A vida escolar, organizada em um só lugar.</h1><p>Turmas, alunos, professores e notas com o acesso certo para cada pessoa.</p></div><small>EJRC · Sistema escolar</small></section><section className="login-side"><form className="login-card" onSubmit={submit}><div className="mobile-brand"><Brand/></div><span className="eyebrow">BEM-VINDO</span><h2>Entre na sua conta</h2><p className="muted">Alunos e professores entram com CPF; secretaria usa e-mail.</p>{message&&<div className="alert" role="alert">{message}</div>}<Field label="E-mail ou CPF" type="text" autoComplete="username" value={email} onChange={e=>setEmail(e.target.value)} required/><Field label="Senha" type="password" autoComplete="current-password" value={password} onChange={e=>setPassword(e.target.value)} required/><p className="muted login-hint">No primeiro acesso, a senha do aluno ou professor são os 4 últimos dígitos do CPF.</p><button className="primary full" disabled={busy}>{busy?'Entrando…':'Entrar'}</button><p className="secure"><Shield size={15}/> Acesso protegido por perfil</p></form></section></main>;}

function Dashboard({profile,page,setPage,onLogout}){const[menu,setMenu]=useState(false),nav=pages.filter(p=>p[3].includes(profile.role)),mainNav=nav.filter(p=>p[0]!=='settings'),visiblePage=nav.some(p=>p[0]===page)?page:'overview',active=nav.find(p=>p[0]===visiblePage)||nav[0];return <div className="shell">{menu&&<button className="scrim" onClick={()=>setMenu(false)} aria-label="Fechar menu"/>}<aside className={`sidebar ${menu?'open':''}`}><div className="sidebar-top"><Brand/><button className="icon mobile-close" onClick={()=>setMenu(false)}><X/></button></div><div className="school-chip"><School size={20}/><div><b>Escola EJRC</b><small>Ano letivo atual</small></div></div><span className="nav-title">MENU PRINCIPAL</span><nav>{mainNav.map(([id,label,Icon])=><button key={id} onClick={()=>{setPage(id);setMenu(false);}} className={`nav-item ${active[0]===id?'selected':''}`}><Icon size={18}/>{label}</button>)}</nav><div className="sidebar-profile"><div className="avatar">{profile.full_name?.[0]?.toUpperCase()}</div><div><b>{profile.full_name}</b><small>{roleName[profile.role]}</small></div>{profile.role==='admin'&&<button className={`icon account-settings ${active[0]==='settings'?'selected':''}`} title="Configurações da conta" aria-label="Configurações da conta" onClick={()=>{setPage('settings');setMenu(false);}}><Settings size={17}/></button>}<button className="icon signout" title="Sair" onClick={onLogout}><LogOut size={17}/></button></div></aside><main className="main"><header className="topbar"><button className="icon menu-toggle" onClick={()=>setMenu(true)} aria-label="Abrir menu"><Menu/></button><div>EJRC <span>/</span> <b>{active[1]}</b></div><div className="top-role">{roleName[profile.role]} <span className="avatar">{profile.full_name?.[0]?.toUpperCase()}</span></div></header><div className="content"><div className="page-title"><span className="eyebrow">PAINEL ESCOLAR</span><h1>{active[1]}</h1><p>{visiblePage==='overview'?`Olá, ${profile.full_name}. Bem-vindo(a) ao sistema.`:pageDescription(visiblePage,profile.role)}</p></div><Content page={visiblePage} profile={profile}/></div></main></div>;}
function pageDescription(page,role){if(page==='grades'&&role==='student')return'Acompanhe suas avaliações e notas.';return({realtime:'Veja as atualizações chegando direto do PostgreSQL.',classes:'Cadastre e organize as turmas.',students:'Consulte os alunos e suas turmas.',teachers:'Gerencie os acessos dos professores.',assignments:'Associe disciplinas e professores às turmas.','exam-correction':'Gere folhas individuais com QR e corrija as respostas digitalizadas.',grades:'Registre e acompanhe as avaliações.',settings:'Altere a senha e proteja o acesso da conta da secretaria.'})[page]||'';}
function Content({page,profile}){if(page==='overview')return <Overview profile={profile}/>;if(page==='realtime')return <RealtimeFeed/>;if(page==='classes')return <Classes/>;if(page==='students')return <Students profile={profile}/>;if(page==='teachers')return <Teachers/>;if(page==='assignments')return <Assignments/>;if(page==='exam-correction')return <ExamCorrection/>;if(page==='settings')return <AccountSettings profile={profile}/>;return <Grades profile={profile}/>;}

function AccountSettings({profile}){
  const [currentPassword,setCurrentPassword]=useState(''),[newPassword,setNewPassword]=useState(''),[confirmPassword,setConfirmPassword]=useState(''),[busy,setBusy]=useState(false),[message,setMessage]=useState(null);
  async function submit(event){event.preventDefault();setMessage(null);if(newPassword!==confirmPassword){setMessage({type:'error',text:'A confirmação não corresponde à nova senha.'});return;}setBusy(true);try{const result=await api.changePassword(currentPassword,newPassword);setCurrentPassword('');setNewPassword('');setConfirmPassword('');setMessage({type:'success',text:result.message});}catch(error){setMessage({type:'error',text:error.message});}finally{setBusy(false);}}
  return <div className="account-settings-page"><section className="panel account-profile-card"><div className="avatar account-avatar">{profile.full_name?.[0]?.toUpperCase()}</div><div><span className="eyebrow">CONTA DA SECRETARIA</span><h2>{profile.full_name}</h2><p>{profile.email}</p></div></section><section className="panel account-security-card"><div className="section-head"><div><h2>Alterar senha</h2><p>Use sua senha atual para definir uma nova senha da conta.</p></div><Shield/></div>{message&&<div className={message.type==='success'?'success-message':'alert'} role="status">{message.text}</div>}<form onSubmit={submit} className="password-form"><Field label="Senha atual" type="password" autoComplete="current-password" value={currentPassword} onChange={event=>setCurrentPassword(event.target.value)} required/><Field label="Nova senha (mínimo de 8 caracteres)" type="password" autoComplete="new-password" minLength={8} value={newPassword} onChange={event=>setNewPassword(event.target.value)} required/><Field label="Confirmar nova senha" type="password" autoComplete="new-password" minLength={8} value={confirmPassword} onChange={event=>setConfirmPassword(event.target.value)} required/><button className="primary password-submit" disabled={busy}>{busy?'Salvando…':'Salvar nova senha'}</button></form></section></div>;
}

function RealtimeFeed(){
  const[rows,setRows]=useState([]),[status,setStatus]=useState(realtimeClient?'connecting':'error'),[error,setError]=useState(realtimeClient?'':'A URL pública do Neon Realtime não foi configurada.');
  useEffect(()=>{
    let active=true,subscription=null,unsubscribe=()=>{};
    if(!realtimeClient)return()=>{};
    fetchSealedRealtimeEvents().then(sealed=>{
      if(!active)return;
      subscription=realtimeClient.subscribe(sealed);
      unsubscribe=subscription.onChange(snapshot=>{
        if(!active)return;
        setStatus(snapshot.status);
        setError(snapshot.error?.message||'');
        if(snapshot.data)setRows(snapshot.data);
      });
    }).catch(cause=>{if(active){setStatus('error');setError(cause.message);}});
    return()=>{active=false;unsubscribe();subscription?.unsubscribe();};
  },[]);
  const statusLabel={connecting:'Conectando…',live:'Ao vivo',stale:'Reconectando…',error:'Falha na conexão',closed:'Desconectado'}[status]||status;
  return <section className="panel realtime-panel">
    <div className="section-head"><div><h2>Atualizações do banco</h2><p>Esta lista recebe mudanças confirmadas sem recarregar a página.</p></div><span className={`live-status ${status==='live'?'is-live':''}`}><i/>{statusLabel}</span></div>
    {error&&<div className="alert" role="alert">{error}</div>}
    {rows.length?<div className="realtime-list">{rows.map(row=><article className="realtime-row" key={row.id}><span className="realtime-dot"/><div><p>{row.message}</p><small>{new Date(row.created_at).toLocaleString('pt-BR')}</small></div></article>)}</div>:<div className="table-state">{status==='live'?'Aguardando a primeira atualização…':'Conectando à consulta ao vivo…'}</div>}
  </section>;
}

function useRows(loader,key=''){const[state,setState]=useState({rows:[],busy:true,error:''}),loaderRef=useRef(loader);useEffect(()=>{loaderRef.current=loader;});const refresh=useCallback(async()=>{setState(s=>({...s,busy:true,error:''}));try{setState({rows:await loaderRef.current()||[],busy:false,error:''});}catch(error){setState({rows:[],busy:false,error:error.message});}},[]);useEffect(()=>{let active=true;loaderRef.current().then(rows=>{if(active)setState({rows:rows||[],busy:false,error:''});}).catch(error=>{if(active)setState({rows:[],busy:false,error:error.message});});return()=>{active=false;};},[key]);return{...state,refresh};}
function TableState({busy,error,empty,children}){if(busy)return <div className="table-state">Carregando…</div>;if(error)return <div className="alert">{error}</div>;if(empty)return <div className="table-state">{children||'Nenhum registro encontrado.'}</div>;return null;}
function Header({title,action,onAction}){return <div className="section-head"><h2>{title}</h2>{action&&<button className="primary" onClick={onAction}><Plus size={17}/>{action}</button>}</div>;}
function Modal({title,close,save,busy,children}){return <div className="modal-wrap" onMouseDown={e=>e.target===e.currentTarget&&close()}><form className="modal" onSubmit={save}><header><h2>{title}</h2><button type="button" className="icon" onClick={close}><X/></button></header><div className="modal-fields">{children}</div><footer><button className="secondary" type="button" onClick={close}>Cancelar</button><button className="primary" disabled={busy}>{busy?'Salvando…':'Salvar'}</button></footer></form></div>;}
function Field({label,options,required=true,...props}){return <label className="field">{label}{options?<select {...props} required={required}><option value="">Selecione</option>{options.map(x=><option key={x.value} value={x.value}>{x.label}</option>)}</select>:<input {...props} required={required}/>}</label>;}
function useToast(){const[toast,setToast]=useState('');const show=s=>{setToast(s);setTimeout(()=>setToast(''),3000);};return{toast,show};}
function Action({children,onClick,disabled}){return <button className="row-action" onClick={onClick} disabled={disabled}>{children}</button>;}
function Status({active}){return <span className={`status ${active?'active':'inactive'}`}>{active?'Ativo':'Inativo'}</span>;}

function Overview({profile}){const[stats,setStats]=useState(null),[recent,setRecent]=useState([]),[error,setError]=useState('');useEffect(()=>{api.dashboard().then(data=>{setStats(data);setRecent(data.recent_grades||[]);}).catch(e=>setError(e.message));},[profile.role]);if(error)return <div className="alert">{error}</div>;if(profile.role==='student')return <section className="panel"><div className="section-head"><div><h2>Notas recentes</h2><p>Suas últimas avaliações registradas.</p></div><BookOpen/></div>{recent.length?recent.map(r=><div className="grade-row" key={r.id}><div><b>{r.evaluation_name}</b><small>{r.term} · {r.assignment?.subject?.name||''}</small></div><strong>{Number(r.score).toLocaleString('pt-BR')}</strong></div>):<div className="table-state">Ainda não há notas cadastradas.</div>}</section>;if(profile.role==='teacher')return <section className="welcome"><BookOpen size={28}/><div><span className="eyebrow">ÁREA DO PROFESSOR</span><h2>Suas turmas e notas</h2><p>Registre notas nas disciplinas atribuídas a você.</p></div></section>;const cards=[['Turmas','classes',School],['Alunos','students',GraduationCap],['Professores','teachers',Users],['Notas lançadas','grades',BookOpen]];return <div className="stack"><div className="stats">{cards.map(([label,key,Icon])=><div className="stat" key={key}><Icon size={20}/><span>{label}</span><b>{stats?.[key]??'—'}</b></div>)}</div><div className="panel"><div className="section-head"><div><h2>Primeiros passos</h2><p>Monte a estrutura para começar a registrar notas.</p></div><Shield/></div><ol className="steps"><li>Cadastre as turmas.</li><li>Adicione alunos e professores.</li><li>Associe disciplinas e professores às turmas.</li><li>Lance as notas.</li></ol></div></div>;}

function Classes(){const q=useRows(()=>api.classes(),'classes'),[open,setOpen]=useState(false),[editing,setEditing]=useState(null),[busy,setBusy]=useState(false),[form,setForm]=useState({name:'',grade_level:'',section:'',academic_year:''}),{toast,show}=useToast();function newClass(){setEditing(null);setForm({name:'',grade_level:'',section:'',academic_year:''});setOpen(true);}async function save(e){e.preventDefault();setBusy(true);try{const payload={...form,grade_level:Number(form.grade_level),...(form.academic_year?{academic_year:Number(form.academic_year)}:{}),section:form.section.toUpperCase()};if(editing)await api.updateClass(editing.id,payload);else await api.createClass(payload);setOpen(false);setEditing(null);q.refresh();show(editing?'Turma atualizada.':'Turma cadastrada.');}catch(error){show(error.message);}finally{setBusy(false);}}async function toggle(row){try{await api.updateClass(row.id,{is_active:!row.is_active});q.refresh();show('Cadastro atualizado.');}catch(error){show(error.message);}}return <><Header title="Turmas cadastradas" action="Nova turma" onAction={newClass}/>{toast&&<div className="toast">{toast}</div>}<div className="panel table-wrap"><TableState busy={q.busy} error={q.error} empty={!q.rows.length}>Nenhuma turma cadastrada ainda.</TableState>{!!q.rows.length&&<table><thead><tr><th>TURMA</th><th>SÉRIE</th><th>ANO</th><th>STATUS</th><th/></tr></thead><tbody>{q.rows.map(r=><tr key={r.id}><td><b>{r.name}</b></td><td>{r.grade_level}º ano · {r.section}</td><td>{r.academic_year}</td><td><Status active={r.is_active}/></td><td><Action onClick={()=>{setEditing(r);setForm({...r,grade_level:String(r.grade_level),academic_year:String(r.academic_year)});setOpen(true);}}>Editar</Action> <Action disabled={!r.is_active} onClick={()=>toggle(r)}>Desativar</Action></td></tr>)}</tbody></table>}</div>{open&&<Modal title={editing?'Editar turma':'Nova turma'} close={()=>setOpen(false)} save={save} busy={busy}><Field label="Nome" value={form.name} onChange={e=>setForm({...form,name:e.target.value})} placeholder="1º Ano A" required/><Field label="Série" options={[1,2,3].map(n=>({value:n,label:`${n}º ano`}))} value={form.grade_level} onChange={e=>setForm({...form,grade_level:e.target.value})}/><Field label="Letra" value={form.section} maxLength={2} onChange={e=>setForm({...form,section:e.target.value})} placeholder="A" required/><Field label="Ano letivo" type="number" min="2020" max="2100" value={form.academic_year} onChange={e=>setForm({...form,academic_year:e.target.value})} required={Boolean(editing)}/></Modal>}</>;}

function Students({profile}) {
  const q=useRows(()=>api.students(),'students-'+profile.id);
  const classes=useRows(()=>api.classes().then(rows=>rows.filter(r=>r.is_active)),'active-classes');
  const [open,setOpen]=useState(false),[editing,setEditing]=useState(null),[busy,setBusy]=useState(false),[pdfBusy,setPdfBusy]=useState(false),[pdfClassId,setPdfClassId]=useState(''),[pdfFile,setPdfFile]=useState(null),[pdfGroups,setPdfGroups]=useState([]),[pdfGroup,setPdfGroup]=useState(''),[pdfImported,setPdfImported]=useState({});
  const pdfGroupInfo=pdfGroups.find(group=>group.id===pdfGroup);
  const [form,setForm]=useState({full_name:'',cpf:'',registration_number:'',class_id:''});
  const {toast,show}=useToast();
  function create(){setEditing(null);setForm({full_name:'',cpf:'',registration_number:'',class_id:''});setOpen(true);}
  async function save(e){
    e.preventDefault();setBusy(true);
    try{
      if(editing) await api.updateStudent(editing.id,{full_name:form.full_name,cpf:form.cpf,registration_number:form.registration_number,class_id:form.class_id});
      else await api.createStudent({...form,class_id:form.class_id});
      setOpen(false);setEditing(null);q.refresh();show(editing?'Aluno atualizado.':'Aluno e acesso cadastrados. Senha inicial: quatro últimos dígitos do CPF.');
    }catch(error){show(error.message);}finally{setBusy(false);}
  }
  async function previewPdf(event){
    const file=event.target.files?.[0];event.target.value='';
    if(!file)return;
    setPdfFile(file);setPdfGroups([]);setPdfGroup('');setPdfImported({});
    setPdfBusy(true);
    try{const result=await api.previewStudentsPdf(file);const groups=result.groups||[];setPdfGroups(groups);setPdfGroup(groups[0]?.id||'');setPdfClassId(groups[0]?.grade_level?(groups[0].target_class_id||''):'');show((groups.length||0)+' grupo(s) e '+result.total+' aluno(s) encontrados no PDF.');}
    catch(error){show(error.message);}
    finally{setPdfBusy(false);}
  }
  async function importPdf(){
    if(!pdfFile||!pdfGroup){show('Selecione um grupo do PDF.');return;}
    if(!pdfClassId){show('Selecione a turma de destino.');return;}
    setPdfBusy(true);
    try{const result=await api.importStudentsPdf(pdfFile,pdfClassId,pdfGroup);q.refresh();setPdfImported(current=>({...current,[pdfGroup]:true}));show(result.created+' aluno(s) importado(s). Selecione outro grupo para continuar. Cadastre o CPF de cada aluno para liberar o login.');}
    catch(error){show(error.message);}
    finally{setPdfBusy(false);}
  }
  async function importAllPdf(){
    if(!pdfFile||!pdfGroups.length){show('Analise primeiro um PDF com grupos de turmas.');return;}
    setPdfBusy(true);
    try{
      const result=await api.importAllStudentsPdf(pdfFile);
      q.refresh();setPdfImported(Object.fromEntries(pdfGroups.map(group=>[group.id,true])));
      show(`Importação concluída: ${result.created} alunos novos, ${result.skipped_existing} já cadastrados, ${result.duplicate_rows_merged} repetições unificadas e ${result.classes_created} turma(s) criada(s). Preencha os CPFs para liberar o login.`);
    }catch(error){show(error.message);}
    finally{setPdfBusy(false);}
  }
  function selectPdfGroup(event){const id=event.target.value;const group=pdfGroups.find(item=>item.id===id);setPdfGroup(id);setPdfClassId(group?.grade_level?(group.target_class_id||''):'');}
  async function toggle(row){try{await api.updateStudent(row.id,{is_active:!row.is_active});q.refresh();show('Cadastro atualizado.');}catch(error){show(error.message);}}
  return <>
    <div className="section-head student-heading"><h2>Alunos cadastrados</h2>{profile.role==='admin'&&<div className="student-actions"><label className="pdf-class-field"><span>{pdfGroupInfo?.grade_level?'Turma detectada':'Turma de destino'}</span><select value={pdfClassId} onChange={event=>setPdfClassId(event.target.value)} disabled={classes.busy||Boolean(pdfGroupInfo?.grade_level)}><option value="">Selecione a turma</option>{classes.rows.map(row=><option key={row.id} value={row.id}>{row.name}</option>)}</select></label><label className={'secondary upload-button '+(pdfBusy?'disabled':'')}><FileUp size={16}/>{pdfBusy?'Lendo PDF…':'Analisar PDF'}<input type="file" accept="application/pdf,.pdf" onChange={previewPdf} disabled={pdfBusy}/></label><button className="primary" onClick={create}><Plus size={17}/>Novo aluno</button></div>}</div>
    {toast&&<div className="toast student-toast">{toast}</div>}
    {profile.role==='admin'&&<p className="pdf-help">PDF com texto selecionável: lista simples <b>Nome | Matrícula</b> ou relatório escolar “Alunos das Turmas”. No relatório, o número inicial identifica o ano e a letra final identifica a turma; o destino é preenchido automaticamente. O CPF pode ser cadastrado depois para liberar o login.</p>}
    {profile.role==='admin'&&pdfGroups.length>0&&<div className="pdf-import-panel"><div><b>{pdfGroups.length>1?`${pdfGroups.length} grupos encontrados`:'Grupo encontrado'}</b><small>{pdfGroupInfo?.target_class_name?`Destino automático: ${pdfGroupInfo.target_class_name} · ${pdfGroupInfo.target_academic_year}`:pdfGroupInfo?.grade_level?`A turma ${pdfGroupInfo.grade_level}${pdfGroupInfo.section} será criada automaticamente se estiver ausente.`:'Lista simples: escolha a turma de destino acima.'}</small></div><label className="pdf-class-field"><span>Grupo de origem</span><select value={pdfGroup} onChange={selectPdfGroup} disabled={pdfBusy}>{pdfGroups.map(group=><option key={group.id} value={group.id}>{group.name} · {group.student_count} alunos{pdfImported[group.id]?' · importado':''}</option>)}</select></label><div className="pdf-import-actions"><button className="primary" onClick={importAllPdf} disabled={pdfBusy||Object.values(pdfImported).length===pdfGroups.length}>{pdfBusy?'Importando…':`Importar todos (${pdfGroups.reduce((total,group)=>total+group.student_count,0)} registros)`}</button><button className="secondary" onClick={importPdf} disabled={pdfBusy||!pdfClassId||pdfImported[pdfGroup]}>{pdfImported[pdfGroup]?'Grupo importado':`Somente este grupo (${pdfGroupInfo?.student_count||0})`}</button></div></div>}
    <div className="panel table-wrap"><TableState busy={q.busy} error={q.error} empty={!q.rows.length}/>{!!q.rows.length&&<table><thead><tr><th>ALUNO</th><th>CPF</th><th>MATRÍCULA</th><th>TURMA</th><th>STATUS</th>{profile.role==='admin'&&<th/>}</tr></thead><tbody>{q.rows.map(r=><tr key={r.id}><td><b>{r.profile?.full_name||'—'}</b></td><td>{r.cpf||'—'}</td><td>{r.registration_number}</td><td>{r.class?.name||'—'}</td><td><Status active={r.is_active}/></td>{profile.role==='admin'&&<td><Action onClick={()=>{setEditing(r);setForm({full_name:r.profile?.full_name||'',cpf:r.cpf||'',registration_number:r.registration_number,class_id:r.class_id});setOpen(true);}}>Editar</Action> <Action onClick={()=>toggle(r)}>{r.is_active?'Desativar':'Reativar'}</Action></td>}</tr>)}</tbody></table>}</div>
    {open&&<Modal title={editing?'Editar aluno':'Cadastrar aluno'} close={()=>setOpen(false)} save={save} busy={busy}><Field label="CPF" inputMode="numeric" maxLength={14} placeholder="000.000.000-00" value={form.cpf} onChange={e=>setForm({...form,cpf:e.target.value})} required/><Field label="Matrícula" value={form.registration_number} onChange={e=>setForm({...form,registration_number:e.target.value})} required/><Field label="Turma" options={classes.rows.map(r=>({value:r.id,label:r.name}))} value={form.class_id} onChange={e=>setForm({...form,class_id:e.target.value})}/><Field label="Nome completo" value={form.full_name} onChange={e=>setForm({...form,full_name:e.target.value})} required/><p className="muted form-hint">O aluno acessa com o CPF e usa, no primeiro login, os quatro últimos dígitos como senha.</p></Modal>}
  </>;
}

function Teachers(){
  const q=useRows(()=>api.teachers(),'teachers');
  const [open,setOpen]=useState(false),[editing,setEditing]=useState(null),[busy,setBusy]=useState(false);
  const [form,setForm]=useState({full_name:'',cpf:'',staff_number:''}),{toast,show}=useToast();
  function create(){setEditing(null);setForm({full_name:'',cpf:'',staff_number:''});setOpen(true);}
  async function save(event){
    event.preventDefault();setBusy(true);
    try{
      if(editing)await api.updateTeacher(editing.id,{full_name:form.full_name,cpf:form.cpf,staff_number:form.staff_number||null});
      else await api.createTeacher(form);
      setOpen(false);setEditing(null);q.refresh();
      show(editing?'Professor atualizado.':'Professor cadastrado. Login: CPF; senha inicial: quatro últimos dígitos.');
    }catch(error){show(error.message);}finally{setBusy(false);}
  }
  async function toggle(row){try{await api.updateTeacher(row.id,{is_active:!row.is_active});q.refresh();show('Cadastro atualizado.');}catch(error){show(error.message);}}
  return <>
    <Header title="Professores cadastrados" action="Novo professor" onAction={create}/>
    {toast&&<div className="toast">{toast}</div>}
    <div className="panel table-wrap"><TableState busy={q.busy} error={q.error} empty={!q.rows.length}/>
      {!!q.rows.length&&<table><thead><tr><th>PROFESSOR</th><th>CPF DE ACESSO</th><th>MATRÍCULA FUNCIONAL</th><th>STATUS</th><th/></tr></thead>
        <tbody>{q.rows.map(row=><tr key={row.id}><td><b>{row.profile?.full_name}</b><small>Login por CPF</small></td><td>{row.cpf||'—'}</td><td>{row.staff_number||'—'}</td><td><Status active={row.is_active}/></td><td><Action onClick={()=>{setEditing(row);setForm({full_name:row.profile?.full_name||'',cpf:row.cpf||'',staff_number:row.staff_number||''});setOpen(true);}}>Editar</Action> <Action onClick={()=>toggle(row)}>{row.is_active?'Desativar':'Reativar'}</Action></td></tr>)}</tbody>
      </table>}
    </div>
    {open&&<Modal title={editing?'Editar professor':'Cadastrar professor'} close={()=>setOpen(false)} save={save} busy={busy}>
      <Field label="Nome completo" value={form.full_name} onChange={event=>setForm({...form,full_name:event.target.value})} required/>
      <Field label="CPF de acesso" inputMode="numeric" maxLength={14} placeholder="000.000.000-00" value={form.cpf} onChange={event=>setForm({...form,cpf:event.target.value})} required/>
      <Field label="Matrícula funcional" required={false} value={form.staff_number} onChange={event=>setForm({...form,staff_number:event.target.value})}/>
      {!editing&&<p className="muted form-hint">A senha inicial é formada pelos quatro últimos dígitos do CPF.</p>}
    </Modal>}
  </>;
}

function Assignments(){const q=useRows(()=>api.assignments(),'assignments'),classes=useRows(()=>api.classes().then(rows=>rows.filter(r=>r.is_active)),'assignment-classes'),teachers=useRows(()=>api.teachers().then(rows=>rows.filter(r=>r.is_active)),'assignment-teachers'),subjects=useRows(()=>api.subjects(),'subjects'),[open,setOpen]=useState(false),[busy,setBusy]=useState(false),[form,setForm]=useState({class_id:'',teacher_id:'',subject_id:'',subject_name:''}),{toast,show}=useToast();async function save(e){e.preventDefault();setBusy(true);try{await api.createAssignment({...form,class_id:form.class_id,teacher_id:form.teacher_id,subject_id:form.subject_id||null});setOpen(false);q.refresh();subjects.refresh();show('Disciplina associada.');}catch(error){show(error.message);}finally{setBusy(false);}}async function toggle(row){try{await api.updateAssignment(row.id,{is_active:!row.is_active});q.refresh();show('Associação atualizada.');}catch(error){show(error.message);}}return <><Header title="Disciplinas por turma" action="Nova associação" onAction={()=>setOpen(true)}/>{toast&&<div className="toast">{toast}</div>}<div className="panel table-wrap"><TableState busy={q.busy} error={q.error} empty={!q.rows.length}/>{!!q.rows.length&&<table><thead><tr><th>TURMA</th><th>DISCIPLINA</th><th>PROFESSOR</th><th>STATUS</th><th/></tr></thead><tbody>{q.rows.map(r=><tr key={r.id}><td>{r.class?.name}</td><td><b>{r.subject?.name}</b></td><td>{r.teacher?.profile?.full_name||'—'}</td><td><Status active={r.is_active}/></td><td><Action disabled={!r.is_active} onClick={()=>toggle(r)}>Desativar</Action></td></tr>)}</tbody></table>}</div>{open&&<Modal title="Associar disciplina" close={()=>setOpen(false)} save={save} busy={busy}><Field label="Turma" options={classes.rows.map(r=>({value:r.id,label:r.name}))} value={form.class_id} onChange={e=>setForm({...form,class_id:e.target.value})}/><Field label="Disciplina existente" options={subjects.rows.map(r=>({value:r.id,label:r.name}))} value={form.subject_id} required={false} onChange={e=>setForm({...form,subject_id:e.target.value})}/><Field label="Ou nova disciplina" required={false} value={form.subject_name} onChange={e=>setForm({...form,subject_name:e.target.value})}/><Field label="Professor" options={teachers.rows.map(r=>({value:r.id,label:r.profile?.full_name||'Professor'}))} value={form.teacher_id} onChange={e=>setForm({...form,teacher_id:e.target.value})}/></Modal>}</>;}

function ExamCorrection(){
  const assignments=useRows(()=>api.assignments(),'exam-assignments');
  const exams=useRows(()=>api.exams(),'exams');
  const [title,setTitle]=useState(''),[assignmentId,setAssignmentId]=useState(''),[term,setTerm]=useState('1º Bimestre');
  const [answerText,setAnswerText]=useState(''),[examFile,setExamFile]=useState(null),[selectedId,setSelectedId]=useState('');
  const [saving,setSaving]=useState(false),[scanning,setScanning]=useState(false),[notice,setNotice]=useState(''),[result,setResult]=useState(null);
  const selected=exams.rows.find(exam=>exam.id===selectedId)||exams.rows[0];
  async function createExam(event){
    event.preventDefault();setNotice('');
    const answerKey=answerText.toUpperCase().split(/[\s,;]+/).filter(Boolean);
    if(!examFile){setNotice('Selecione o PDF da prova.');return;}
    if(answerKey.length>20){setNotice('O gabarito pode ter no máximo 20 questões.');return;}
    if(!answerKey.length||answerKey.some(answer=>!['A','B','C','D','E'].includes(answer))){setNotice('Digite as respostas do gabarito usando A, B, C, D ou E, separadas por vírgula.');return;}
    setSaving(true);
    try{
      const created=await api.createExam({title,class_subject_id:assignmentId,term,answer_key:JSON.stringify(answerKey),file:examFile});
      await exams.refresh();setSelectedId(created.id);setTitle('');setAnswerText('');setExamFile(null);event.target.reset();setNotice('Prova e gabarito salvos. Agora gere as folhas individuais com QR.');
    }catch(error){setNotice(error.message);}finally{setSaving(false);}
  }
  async function download(blob,name){const url=URL.createObjectURL(blob);const link=document.createElement('a');link.href=url;link.download=name;link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
  async function getSheets(){try{await download(await api.examSheets(selected.id),'folhas-resposta-'+selected.title+'.pdf');}catch(error){setNotice(error.message);}}
  async function getExamPdf(){try{await download(await api.examPdf(selected.id),'prova-'+selected.title+'.pdf');}catch(error){setNotice(error.message);}}
  async function scanFiles(event){
    const files=Array.from(event.target.files||[]);event.target.value='';if(!files.length||!selected)return;
    setScanning(true);setNotice('');setResult(null);
    try{const response=await api.scanExam(selected.id,files);setResult(response);await exams.refresh();setNotice(response.corrected.length+' folha(s) corrigida(s); as notas foram lançadas automaticamente.');}
    catch(error){setNotice(error.message);}finally{setScanning(false);}
  }
  return <div className="stack exam-tool">
    {notice&&<div className={result?.errors?.length?'alert':'toast exam-notice'}>{notice}</div>}
    <section className="panel">
      <div className="section-head"><div><h2>Nova prova para correção</h2><p>Envie a prova, selecione a turma e digite o gabarito objetivo.</p></div><ScanLine/></div>
      <form className="exam-create-form" onSubmit={createExam}>
        <Field label="Nome da avaliação" value={title} onChange={event=>setTitle(event.target.value)} placeholder="Prova de Matemática — 1º bimestre" required/>
        <Field label="Turma · disciplina" options={assignments.rows.filter(row=>row.is_active).map(row=>({value:row.id,label:row.class?.name+' · '+row.subject?.name}))} value={assignmentId} onChange={event=>setAssignmentId(event.target.value)}/>
        <Field label="Bimestre" options={['1º Bimestre','2º Bimestre','3º Bimestre','4º Bimestre'].map(value=>({value,label:value}))} value={term} onChange={event=>setTerm(event.target.value)}/>
        <Field label="Gabarito (A–E, separado por vírgula)" value={answerText} onChange={event=>setAnswerText(event.target.value)} placeholder="A, C, B, D, E, A" required/>
        <label className="field exam-file">PDF da prova<input type="file" accept="application/pdf,.pdf" onChange={event=>setExamFile(event.target.files?.[0]||null)} required/><small>{examFile?.name||'PDF até 20 MB'}</small></label>
        <div className="exam-create-footer"><p>Até 20 questões objetivas. As folhas individuais são organizadas em quatro por página A4.</p><button className="primary" disabled={saving||assignments.busy||!assignments.rows.length}>{saving?'Salvando…':'Salvar prova e gabarito'}</button></div>
      </form>
    </section>
    <section className="panel">
      <div className="section-head"><div><h2>Provas cadastradas</h2><p>Gere as folhas com QR ou envie as folhas preenchidas para correção.</p></div></div>
      <TableState busy={exams.busy} error={exams.error} empty={!exams.rows.length}>Nenhuma prova cadastrada.</TableState>
      {!!exams.rows.length&&<div className="table-wrap"><table><thead><tr><th>AVALIAÇÃO</th><th>TURMA · DISCIPLINA</th><th>QUESTÕES</th><th>ALUNOS ATIVOS</th><th>FOLHAS</th><th>CORRIGIDAS</th><th/></tr></thead><tbody>{exams.rows.map(exam=><tr key={exam.id} className={selected?.id===exam.id?'exam-selected':''}><td><b>{exam.title}</b><small>{exam.term}</small></td><td>{exam.assignment?.class?.name} · {exam.assignment?.subject?.name}</td><td>{exam.question_count}</td><td>{exam.active_students}</td><td>{exam.sheets}</td><td>{exam.corrected}</td><td><Action onClick={()=>{setSelectedId(exam.id);setResult(null);}}>Abrir</Action></td></tr>)}</tbody></table></div>}
      {selected&&<div className="exam-actions"><button className="secondary" onClick={getExamPdf}><Download size={16}/>Baixar PDF da prova</button><button className="primary" onClick={getSheets} disabled={!selected.active_students} title={!selected.active_students?'Cadastre alunos nesta turma antes de gerar as folhas':''}><FileUp size={16}/>Gerar folhas (4 por página)</button><label className={'secondary scan-upload '+(scanning||!selected.active_students?'disabled':'')}><ScanLine size={16}/>{scanning?'Lendo folhas…':'Digitalizar folhas preenchidas'}<input type="file" accept="application/pdf,image/*" capture="environment" multiple onChange={scanFiles} disabled={scanning||!selected.active_students}/></label></div>}
      {selected&&<p className="exam-scan-hint">{selected.active_students?<>O PDF traz quatro cartões em cada página A4; corte nas linhas pontilhadas. O QR identifica prova e aluno. Digitalize os cartões preenchidos para lançar as notas automaticamente.</>:<>Esta prova está ligada a uma turma sem alunos ativos. Cadastre ou importe os alunos dessa turma para gerar folhas com QR.</>}</p>}
      {result&&<div className="exam-results">{result.corrected.map((row,index)=><div key={row.registration_number+'-'+index}><b>{row.student}</b><span>{row.correct}/{row.total} certas · nota {Number(row.score).toLocaleString('pt-BR')}</span></div>)}{result.errors.map((row,index)=><div className="exam-result-error" key={row.file+'-'+index}><b>{row.file}</b><span>{row.error}</span></div>)}</div>}
    </section>
  </div>;
}

function Grades({ profile }) {
  const assignments = useRows(() => api.assignments(), `grade-assignments-${profile.id}`);
  const [assignmentId, setAssignmentId] = useState('');
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState(null);
  const [form, setForm] = useState({ student_id: '', evaluation_name: '', term: '1º Bimestre', score: '' });
  const { toast, show } = useToast();
  const selected = assignments.rows.find(row => row.id === assignmentId) || assignments.rows[0];
  const selectedId = selected?.id;
  const studentRows = useRows(
    () => profile.role === 'student' || !selected
      ? Promise.resolve([])
      : api.students().then(rows => rows.filter(row => row.class_id === selected.class_id && row.is_active)),
    `grade-students-${profile.role}-${profile.id}-${selectedId || 'none'}`,
  );
  const gradeRows = useRows(
    () => api.grades(profile.role === 'admin' ? selectedId : undefined),
    `grades-${profile.role}-${selectedId || 'all'}`,
  );
  const visibleGrades = profile.role === 'teacher' && selectedId
    ? gradeRows.rows.filter(row => row.class_subject_id === selectedId)
    : gradeRows.rows;

  async function save(event) {
    event.preventDefault();
    setBusy(true);
    try {
      if (editing) {
        await api.updateGrade(editing.id, {
          evaluation_name: form.evaluation_name,
          term: form.term,
          score: Number(form.score),
        });
      } else {
        await api.createGrade({
          ...form,
          score: Number(form.score),
          class_subject_id: selectedId,
        });
      }
      setEditing(null);
      setForm({ student_id: '', evaluation_name: '', term: '1º Bimestre', score: '' });
      await gradeRows.refresh();
      show(editing ? 'Nota atualizada.' : 'Nota lançada.');
    } catch (error) {
      show(error.message);
    } finally {
      setBusy(false);
    }
  }

  async function remove(row) {
    if (!window.confirm('Excluir esta nota?')) return;
    try {
      await api.deleteGrade(row.id);
      await gradeRows.refresh();
      show('Nota excluída.');
    } catch (error) {
      show(error.message);
    }
  }

  return <div className="stack">
    {toast && <div className="toast">{toast}</div>}
    {profile.role !== 'student' && <section className="panel">
      <div className="section-head"><div><h2>Lançar nota</h2><p>Informe uma nota de 0 a 10.</p></div><BookOpen/></div>
      {selected ? <>
        <Field label="Turma · disciplina" options={assignments.rows.map(row => ({ value: row.id, label: `${row.class?.name} · ${row.subject?.name}` }))} value={selectedId} onChange={event => setAssignmentId(event.target.value)}/>
        <form className="grade-form" onSubmit={save}>
          <Field label="Aluno" options={studentRows.rows.map(row => ({ value: row.id, label: `${row.profile?.full_name} · ${row.registration_number}` }))} value={form.student_id} onChange={event => setForm({ ...form, student_id: event.target.value })}/>
          <Field label="Avaliação" value={form.evaluation_name} onChange={event => setForm({ ...form, evaluation_name: event.target.value })} placeholder="Prova 1" required/>
          <Field label="Período" options={['1º Bimestre','2º Bimestre','3º Bimestre','4º Bimestre'].map(value => ({ value, label: value }))} value={form.term} onChange={event => setForm({ ...form, term: event.target.value })}/>
          <Field label="Nota" type="number" min="0" max="10" step="0.1" value={form.score} onChange={event => setForm({ ...form, score: event.target.value })} required/>
          <button className="primary grade-button" disabled={busy || studentRows.busy || !studentRows.rows.length}>{busy ? 'Salvando…' : 'Salvar nota'}</button>
        </form>
      </> : <div className="table-state">Nenhuma turma ou disciplina atribuída a você.</div>}
    </section>}
    {gradeRows.error && <div className="alert">{gradeRows.error}</div>}
    {profile.role === 'student' && <div className="privacy"><Shield size={17}/> Seu perfil exibe somente suas próprias notas.</div>}
    <section className="panel table-wrap">
      <Header title={profile.role === 'student' ? 'Minhas notas' : 'Notas registradas'}/>
      <TableState busy={gradeRows.busy} error="" empty={!visibleGrades.length}>Nenhuma nota cadastrada.</TableState>
      {!!visibleGrades.length && <table><thead><tr><th>ALUNO</th><th>TURMA · DISCIPLINA</th><th>AVALIAÇÃO</th><th>PERÍODO</th><th>NOTA</th>{profile.role !== 'student' && <th/>}</tr></thead><tbody>
        {visibleGrades.map(row => <tr key={row.id}>
          <td><b>{row.student?.profile?.full_name || 'Você'}</b><small>{row.student?.registration_number || ''}</small></td>
          <td>{row.assignment?.class?.name || '—'} · {row.assignment?.subject?.name || '—'}</td>
          <td>{row.evaluation_name}</td><td>{row.term}</td>
          <td><b className={Number(row.score) >= 6 ? 'score-pass' : 'score-low'}>{Number(row.score).toLocaleString('pt-BR')}</b></td>
          {profile.role !== 'student' && <td><Action onClick={() => { setEditing(row); setForm({ student_id: row.student_id, evaluation_name: row.evaluation_name, term: row.term, score: String(row.score) }); }}>Editar</Action> <Action onClick={() => remove(row)}>Excluir</Action></td>}
        </tr>)}
      </tbody></table>}
    </section>
    {editing && <Modal title="Editar nota" close={() => setEditing(null)} save={save} busy={busy}>
      <Field label="Avaliação" value={form.evaluation_name} onChange={event => setForm({ ...form, evaluation_name: event.target.value })} required/>
      <Field label="Período" options={['1º Bimestre','2º Bimestre','3º Bimestre','4º Bimestre'].map(value => ({ value, label: value }))} value={form.term} onChange={event => setForm({ ...form, term: event.target.value })}/>
      <Field label="Nota" type="number" min="0" max="10" step="0.1" value={form.score} onChange={event => setForm({ ...form, score: event.target.value })} required/>
    </Modal>}
  </div>;
}
