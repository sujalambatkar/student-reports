import axios from "axios";

// The session is an httpOnly cookie: the browser attaches it, so no token is stored or read here.
// X-Requested-With is required by the server on every state-changing request (CSRF protection): browsers cannot
// add a custom header to a cross-site request unless the server's CORS policy allows that origin.
const API = axios.create({
  baseURL: process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000",
  withCredentials: true,
  headers: { "X-Requested-With": "XMLHttpRequest" },
});

// Tokens used to live in localStorage; drop any that an older version left in this browser.
if (typeof window !== "undefined") localStorage.removeItem("auth_token");

// Session expired or missing: forget the UI hints and go to the login page
API.interceptors.response.use(
  (response) => response,
  (error) => {
    const isLoginRequest = error.config?.url === "/auth/login";
    if (error.response?.status === 401 && !isLoginRequest && typeof window !== "undefined") {
      ["auth_role", "auth_email", "auth_org_id", "auth_lab_id", "auth_token"].forEach((k) => localStorage.removeItem(k));
      if (window.location.pathname !== "/login") window.location.href = "/login";
    }
    return Promise.reject(error);
  }
);

// Teacher APIs
export const getOrganizations = () => API.get("/teacher/organizations");
export const getLabs = (orgId: string) => API.get(`/teacher/labs/${orgId}`);
export const getSchools = (labId: string) => API.get(`/teacher/schools/${labId}`);
export const getMedium = (schoolId: string) => API.get(`/teacher/medium/${schoolId}`);
export const getAcademicYears = (schoolId: string) => API.get(`/teacher/academic-years/${schoolId}`);
export const getSubjects = (schoolId: string, academicYear: string) => API.get(`/teacher/subjects/${schoolId}/${academicYear}`);
export const getBatches = (schoolId: string, academicYear: string, subjectId: string) => API.get(`/teacher/batches/${schoolId}/${academicYear}/${subjectId}`);
export const getStudents = (schoolId: string, academicYear: string, subjectId: string, batchId: string, search: string = "") => API.get(`/teacher/students/${schoolId}/${academicYear}/${subjectId}/${batchId}`, { params: { search } });
// Report APIs
export const getRubric = (subjectName: string) => API.get(`/report/rubric/${encodeURIComponent(subjectName)}`);
export const generateReport = (data: any) => API.post("/report/generate", data);
export const getAllReports = (search?: string) => API.get(`/report/all${search ? `?search=${search}` : ""}`);

// Admin APIs
export const addOrg = (data: any) => API.post("/admin/organizations", data);
export const getAllOrgs = () => API.get("/admin/organizations");
export const addLab = (data: any) => API.post("/admin/labs", data);
export const addSchool = (data: any) => API.post("/admin/schools", data);
export const addSubject = (data: any) => API.post("/admin/subjects", data);
export const addStudent = (data: any) => API.post("/admin/students", data);
export const getAllStudents = (filters?: any) => API.get("/admin/students", { params: filters });
export const getAllSchools = () => API.get("/admin/schools");
export const getAllSubjects = () => API.get("/admin/subjects");
export const getAllLabs = () => API.get("/admin/labs");
export const getAllBatches = (filters?: any) => API.get("/admin/batches", { params: filters });
export const addBatch = (data: any) => API.post("/admin/batches", data);
export const deleteBatch = (id: string) => API.delete(`/admin/batches/${id}`);

// delete elements
export const deleteOrg = (id: string) => API.delete(`/admin/organizations/${id}`);
export const deleteLab = (id: string) => API.delete(`/admin/labs/${id}`);
export const deleteSchool = (id: string) => API.delete(`/admin/schools/${id}`);
export const deleteSubject = (id: string) => API.delete(`/admin/subjects/${id}`);
export const deleteStudent = (id: string) => API.delete(`/admin/students/${id}`);
export const updateStudent = (id: string, data: any) => API.put(`/admin/students/${id}`, data);
export const updateOrg = (id: string, data: any) => API.put(`/admin/organizations/${id}`, data);
export const updateLab = (id: string, data: any) => API.put(`/admin/labs/${id}`, data);
export const updateSchool = (id: string, data: any) => API.put(`/admin/schools/${id}`, data);
export const updateSubject = (id: string, data: any) => API.put(`/admin/subjects/${id}`, data);
export const updateBatch = (id: string, data: any) => API.put(`/admin/batches/${id}`, data);

export const bulkImport = (file: FormData) => API.post("/admin/bulk-import", file, {
  headers: { "Content-Type": "multipart/form-data" }
});
export const downloadTemplate = () => API.get("/admin/bulk-template", { responseType: "blob" });
export const getStats = () => API.get("/admin/stats");
export const getAdminAcademicYears = (schoolId: string) => API.get(`/admin/academic-years/${schoolId}`);

export const getFilteredReports = (filters?: any) => API.get("/report/filter", { params: filters });
export const deleteReport = (id: number) => API.delete(`/report/${id}`);

// PDFs are not embedded in list responses; fetch (and save) one on demand.
export const downloadReportPdf = async (id: number, filename: string) => {
  const res = await API.get(`/report/${id}/pdf`, { responseType: "blob" });
  const url = window.URL.createObjectURL(new Blob([res.data], { type: "application/pdf" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  window.URL.revokeObjectURL(url);
};
export const downloadBatchReports = (batchId: string) => API.get(`/report/batch-download/${batchId}`, { responseType: "blob" });

export const downloadRubricTemplate = () => API.get("/admin/rubric-template", { responseType: "blob" });
export const uploadRubric = (file: FormData) => API.post("/admin/upload-rubric", file, {
  headers: { "Content-Type": "multipart/form-data" }
});

// Auth APIs
export const loginUser = (data: any) => API.post("/auth/login", data);
export const logoutUser = () => API.post("/auth/logout");
export const createUser = (data: any) => API.post("/auth/create-user", data);
export const getUsers = () => API.get("/auth/users");
export const deleteUser = (email: string) => API.delete(`/auth/users/${email}`);
export const getMe = () => API.get("/auth/me");

export default API;

export const resetPassword = (data: any) => API.post("/auth/reset-password", data);

export const searchStudent = (name: string) => API.get(`/teacher/search-student`, { params: { name } });

export const getStudentReports = (studentId: string) => API.get(`/report/student/${studentId}`);
export const saveDraft = (data: any) => API.post("/report/save-draft", data);
export const generateFromDraft = (draftId: number) => API.post(`/report/generate-from-draft/${draftId}`);
export const getPendingStudents = (batchId: string) => API.get(`/report/pending-students/${batchId}`);
export const generateAllDrafts = (batchId: string) => API.post(`/report/generate-all-drafts/${batchId}`);
export const getGenerateJob = (jobId: number) => API.get(`/report/jobs/${jobId}`);