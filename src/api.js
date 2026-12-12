const TOKEN_KEY = 'ejrc_access_token';
const LEGACY_TOKEN_KEY = 'erem_access_token';
const API_BASE_URL = (import.meta.env.VITE_API_URL || '').replace(/\/+$/, '');

function apiUrl(path) { return `${API_BASE_URL}${path}`; }
function isJson(response) { return (response.headers.get('content-type') || '').toLowerCase().includes('application/json'); }

function getToken() {
  const token = localStorage.getItem(TOKEN_KEY) || localStorage.getItem(LEGACY_TOKEN_KEY);
  if (token && !localStorage.getItem(TOKEN_KEY)) {
    localStorage.setItem(TOKEN_KEY, token);
    localStorage.removeItem(LEGACY_TOKEN_KEY);
  }
  return token;
}
async function request(path, options = {}) {
  const multipart = typeof FormData !== 'undefined' && options.body instanceof FormData;
  const headers = { Accept: 'application/json', ...(options.body && !multipart ? { 'Content-Type': 'application/json' } : {}), ...(getToken() ? { Authorization: `Bearer ${getToken()}` } : {}), ...options.headers };
  const response = await fetch(apiUrl(path), { ...options, headers, body: options.body ? (multipart ? options.body : JSON.stringify(options.body)) : undefined });
  if (response.status === 204) return null;
  if (!isJson(response)) throw new Error('A API respondeu com uma página HTML. Configure VITE_API_URL para apontar ao servidor da API ou crie um proxy /api no host.');
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = data.detail;
    const message = typeof detail === 'string' ? detail : detail?.message ? `${detail.message}${detail.errors?.length ? `\n${detail.errors.join('\n')}` : ''}` : data.message;
    throw new Error(message || 'Não foi possível concluir a solicitação.');
  }
  return data;
}

async function requestBlob(path) {
  const response = await fetch(apiUrl(path), { headers: getToken() ? { Authorization: `Bearer ${getToken()}` } : {} });
  if ((response.headers.get('content-type') || '').toLowerCase().includes('text/html')) {
    throw new Error('O servidor devolveu a página do site no lugar do PDF. Verifique VITE_API_URL ou o proxy /api do host.');
  }
  if (!response.ok) {
    if (!isJson(response)) throw new Error('A API respondeu com uma página HTML. Verifique VITE_API_URL ou o proxy /api do host.');
    const data = await response.json().catch(() => ({}));
    throw new Error(data.detail || 'Não foi possível baixar o arquivo.');
  }
  return response.blob();
}

export const api = {
  async login(email, password) {
    const result = await request('/api/auth/login', { method: 'POST', body: { email, password } });
    localStorage.setItem(TOKEN_KEY, result.access_token);
    localStorage.removeItem(LEGACY_TOKEN_KEY);
    return result.user;
  },
  me: () => request('/api/auth/me'),
  changePassword: (current_password, new_password) => request('/api/auth/change-password', { method: 'POST', body: { current_password, new_password } }),
  logout() { localStorage.removeItem(TOKEN_KEY); localStorage.removeItem(LEGACY_TOKEN_KEY); },
  dashboard: () => request('/api/dashboard'),
  classes: () => request('/api/classes'),
  createClass: payload => request('/api/classes', { method: 'POST', body: payload }),
  updateClass: (id, payload) => request(`/api/classes/${id}`, { method: 'PATCH', body: payload }),
  students: () => request('/api/students'),
  createStudent: payload => request('/api/students', { method: 'POST', body: payload }),
  previewStudentsPdf: file => { const body = new FormData(); body.append('file', file); return request('/api/students/import-pdf/preview', { method: 'POST', body }); },
  importStudentsPdf: (file, classId, sourceGroup) => { const body = new FormData(); body.append('file', file); body.append('class_id', classId); body.append('source_group', sourceGroup); return request('/api/students/import-pdf', { method: 'POST', body }); },
  importAllStudentsPdf: file => { const body = new FormData(); body.append('file', file); return request('/api/students/import-pdf/all', { method: 'POST', body }); },
  exams: () => request('/api/exams'),
  createExam: payload => { const body = new FormData(); Object.entries(payload).forEach(([key, value]) => body.append(key, value)); return request('/api/exams', { method: 'POST', body }); },
  examSheets: id => requestBlob(`/api/exams/${id}/sheets.pdf`),
  examPdf: id => requestBlob(`/api/exams/${id}/pdf`),
  scanExam: (id, files) => { const body = new FormData(); files.forEach(file => body.append('files', file)); return request(`/api/exams/${id}/scan`, { method: 'POST', body }); },
  updateStudent: (id, payload) => request(`/api/students/${id}`, { method: 'PATCH', body: payload }),
  teachers: () => request('/api/teachers'),
  createTeacher: payload => request('/api/teachers', { method: 'POST', body: payload }),
  updateTeacher: (id, payload) => request(`/api/teachers/${id}`, { method: 'PATCH', body: payload }),
  subjects: () => request('/api/subjects'),
  assignments: () => request('/api/assignments'),
  createAssignment: payload => request('/api/assignments', { method: 'POST', body: payload }),
  updateAssignment: (id, payload) => request(`/api/assignments/${id}`, { method: 'PATCH', body: payload }),
  grades: classSubjectId => request(`/api/grades${classSubjectId ? `?class_subject_id=${encodeURIComponent(classSubjectId)}` : ''}`),
  createGrade: payload => request('/api/grades', { method: 'POST', body: payload }),
  updateGrade: (id, payload) => request(`/api/grades/${id}`, { method: 'PATCH', body: payload }),
  deleteGrade: id => request(`/api/grades/${id}`, { method: 'DELETE' }),
};

export function hasSession() { return Boolean(getToken()); }
