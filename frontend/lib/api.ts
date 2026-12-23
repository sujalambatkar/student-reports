import axios from "axios";

// The session is an httpOnly cookie: the browser attaches it, so no token is stored or read here.
// X-Requested-With is required by the server on every state-changing request (CSRF protection): browsers cannot
// add a custom header to a cross-site request unless the server's CORS policy allows that origin.
const API = axios.create({
  baseURL: process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000",
  withCredentials: true,
  headers: { "X-Requested-With": "XMLHttpRequest" },
});

// Request payload types. The server validates every field; these document what each call sends and let the compiler
// catch typos at the call sites. Entity ids are optional because the server generates them from the name.
type Query = Record<string, string | number | boolean | undefined>;
type Payload = Record<string, unknown>;
export interface OrgInput { org_name: string; org_id?: string }
export interface LabInput { lab_name: string; org_id: string; lab_id?: string }
export interface SchoolInput { school_name: string; lab_id: string; medium: string; school_id?: string }
export interface SubjectInput { subject_name: string; school_id: string; academic_year: string; subject_id?: string }
export interface BatchInput { batch_name: string; school_id: string; subject_id: string; academic_year: string; batch_id?: string }
export interface StudentInput { student_name: string; school_id: string; academic_year: string; subject_id: string; batch_id: string; student_id?: string }
export interface LoginInput { email: string; password: string }
export interface CreateUserInput { email: string; password: string; role: string; org_id?: string; lab_id?: string }
export interface ResetPasswordInput { email: string; new_password: string }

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
export const generateReport = (data: Payload) => API.post("/report/generate", data);
export const getAllReports = (search?: string) => API.get(`/report/all${search ? `?search=${search}` : ""}`);

// Admin APIs
export const addOrg = (data: OrgInput) => API.post("/admin/organizations", data);
export const getAllOrgs = () => API.get("/admin/organizations");
export const addLab = (data: LabInput) => API.post("/admin/labs", data);
export const addSchool = (data: SchoolInput) => API.post("/admin/schools", data);
export const addSubject = (data: SubjectInput) => API.post("/admin/subjects", data);
export const addStudent = (data: StudentInput) => API.post("/admin/students", data);
export const getAllStudents = (filters?: Query) => API.get("/admin/students", { params: filters });
export const getAllSchools = () => API.get("/admin/schools");
export const getAllSubjects = () => API.get("/admin/subjects");
export const getAllLabs = () => API.get("/admin/labs");
export const getAllBatches = (filters?: Query) => API.get("/admin/batches", { params: filters });
export const addBatch = (data: BatchInput) => API.post("/admin/batches", data);
export const deleteBatch = (id: string) => API.delete(`/admin/batches/${id}`);

// delete elements
export const deleteOrg = (id: string) => API.delete(`/admin/organizations/${id}`);
export const deleteLab = (id: string) => API.delete(`/admin/labs/${id}`);
export const deleteSchool = (id: string) => API.delete(`/admin/schools/${id}`);
export const deleteSubject = (id: string) => API.delete(`/admin/subjects/${id}`);
export const deleteStudent = (id: string) => API.delete(`/admin/students/${id}`);
export const updateStudent = (id: string, data: Partial<StudentInput>) => API.put(`/admin/students/${id}`, data);
export const updateOrg = (id: string, data: Partial<OrgInput>) => API.put(`/admin/organizations/${id}`, data);
export const updateLab = (id: string, data: Partial<LabInput>) => API.put(`/admin/labs/${id}`, data);
export const updateSchool = (id: string, data: Partial<SchoolInput>) => API.put(`/admin/schools/${id}`, data);
export const updateSubject = (id: string, data: Partial<SubjectInput>) => API.put(`/admin/subjects/${id}`, data);
export const updateBatch = (id: string, data: Partial<BatchInput>) => API.put(`/admin/batches/${id}`, data);

// Default is all-or-nothing: any bad row cancels the whole import. skipErrors imports the valid rows and reports the rest.
export const bulkImport = (file: FormData, skipErrors = false) => API.post("/admin/bulk-import", file, {
  params: skipErrors ? { skip_errors: true } : undefined,
  headers: { "Content-Type": "multipart/form-data" }
});
export const downloadTemplate = () => API.get("/admin/bulk-template", { responseType: "blob" });
export const getStats = () => API.get("/admin/stats");
export const getAdminAcademicYears = (schoolId: string) => API.get(`/admin/academic-years/${schoolId}`);

export const getFilteredReports = (filters?: Query) => API.get("/report/filter", { params: filters });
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
export const loginUser = (data: LoginInput) => API.post("/auth/login", data);
export const logoutUser = () => API.post("/auth/logout");
export const createUser = (data: CreateUserInput) => API.post("/auth/create-user", data);
export const getUsers = () => API.get("/auth/users");
export const deleteUser = (email: string) => API.delete(`/auth/users/${email}`);
export const getMe = () => API.get("/auth/me");

export default API;

export const resetPassword = (data: ResetPasswordInput) => API.post("/auth/reset-password", data);

export const searchStudent = (name: string) => API.get(`/teacher/search-student`, { params: { name } });

export const getStudentReports = (studentId: string) => API.get(`/report/student/${studentId}`);
export const saveDraft = (data: Payload) => API.post("/report/save-draft", data);
export const generateFromDraft = (draftId: number) => API.post(`/report/generate-from-draft/${draftId}`);
export const getPendingStudents = (batchId: string) => API.get(`/report/pending-students/${batchId}`);
export const generateAllDrafts = (batchId: string) => API.post(`/report/generate-all-drafts/${batchId}`);
export const getGenerateJob = (jobId: number) => API.get(`/report/jobs/${jobId}`);