"use client";
import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { isAxiosError } from "axios";
import {
  getAllOrgs, getAllLabs, getAllSchools, getAllStudents, getAllSubjects, getAllBatches,
  addOrg, addLab, addSchool, addSubject, addStudent, addBatch,
  deleteOrg, deleteLab, deleteSchool, deleteSubject, deleteStudent, deleteBatch,
  bulkImport, downloadTemplate, getStats, updateStudent,
  updateOrg, updateLab, updateSchool, updateSubject, updateBatch,
  getOrganizations, getLabs, getSchools, getAcademicYears, getSubjects, getBatches, getStudents,downloadRubricTemplate, uploadRubric
} from "@/lib/api";

import { withAuth } from "@/lib/withAuth";
import { logout } from "@/lib/auth";
import { useRouter } from "next/navigation";

function AdminPage() {
  const router = useRouter();
  const [activeTab, setActiveTab] = useState("organizations");

  const [orgs, setOrgs] = useState<any[]>([]);
  const [labs, setLabs] = useState<any[]>([]);
  const [schools, setSchools] = useState<any[]>([]);
  const [subjects, setSubjects] = useState<any[]>([]);
  const [batches, setBatches] = useState<any[]>([]);
  const [students, setStudents] = useState<any[]>([]);
  const [studentPage, setStudentPage] = useState(1);
  const [studentPages, setStudentPages] = useState(1);
  const [studentTotal, setStudentTotal] = useState(0);
  const STUDENT_PAGE_SIZE = 50;
  const searchTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const [studentFilters, setStudentFilters] = useState({
    org_id: "", lab_id: "", school_id: "", academic_year: "", subject_id: "", batch_id: "", search: ""
  });

  const [orgForm, setOrgForm] = useState({ org_id: "", org_name: "" });
  const [labForm, setLabForm] = useState({ lab_id: "", lab_name: "", org_id: "" });
  const [schoolForm, setSchoolForm] = useState({ school_id: "", school_name: "", lab_id: "", medium: "" });
  const [subjectForm, setSubjectForm] = useState({ subject_id: "", subject_name: "", school_id: "", academic_year: "" });
  const [batchForm, setBatchForm] = useState({ batch_id: "", batch_name: "", school_id: "", subject_id: "", academic_year: "" });
  const [studentForm, setStudentForm] = useState({ student_id: "", student_name: "", school_id: "", academic_year: "", subject_id: "", batch_id: "" });

  const [successMsg, setSuccessMsg] = useState("");

  const [successType, setSuccessType] = useState<"success" | "error">("success");

  const showSuccess = (msg: string, type: "success" | "error" = "success") => {
      setSuccessMsg(msg);
      setSuccessType(type);
      setTimeout(() => setSuccessMsg(""), 3000);
    };

  // Drill-down handlers
  // The overview "Students" card lists every student, so it pages through the server like the Students tab does
  const [shortcutMode, setShortcutMode] = useState(false);
  const [shortcutPage, setShortcutPage] = useState(1);
  const [shortcutPages, setShortcutPages] = useState(1);
  const [shortcutTotal, setShortcutTotal] = useState(0);
  const [shortcutLoading, setShortcutLoading] = useState(false);
  const shortcutRequest = useRef(0); // ignore a slow response that arrives after a newer click

  const loadShortcutStudents = async (page: number) => {
    const request = ++shortcutRequest.current;
    setShortcutLoading(true);
    try {
      const res = await getAllStudents({ page, limit: STUDENT_PAGE_SIZE });
      if (request !== shortcutRequest.current) return;
      if (res.data.students.length === 0 && page > 1) { // the last page emptied (students were deleted): step back
        await loadShortcutStudents(page - 1);
        return;
      }
      setFilteredStudents(res.data.students);
      setShortcutTotal(res.data.total);
      setShortcutPages(res.data.pages);
      setShortcutPage(res.data.page);
    } catch {
      if (request === shortcutRequest.current) showSuccess("Could not load students", "error");
    } finally {
      if (request === shortcutRequest.current) setShortcutLoading(false);
    }
  };

  const handleOverviewClick = (level: string) => {
    setShortcutMode(level === "students");
    setViewLevel(level as any);
    setSelectedOrg(null);
    setSelectedLab(null);
    setSelectedSchool(null);
    setSelectedSubject(null);
    setSelectedBatch(null);
    setSelectedAcademicYear(null);

    // Pre-load all data for whichever level was clicked
    if (level === "labs") setFilteredLabs(labs);
    if (level === "schools") setFilteredSchools(schools);
    if (level === "subjects") setFilteredSubjects(subjects);
    if (level === "batches") setFilteredBatches(batches);
    if (level === "students") { setFilteredStudents([]); loadShortcutStudents(1); }
  };

  const handleOrgClick = async (orgId: string) => {
    setSelectedOrg(orgId);
    const res = await getLabs(orgId);
    setFilteredLabs(res.data);
    setViewLevel("labs");
  };

  const handleLabClick = async (labId: string) => {
    setSelectedLab(labId);
    const res = await getSchools(labId);
    setFilteredSchools(res.data);
    setViewLevel("schools");
  };

  const handleSchoolClick = async (schoolId: string) => {
    setSelectedSchool(schoolId);
    const ayRes = await getAcademicYears(schoolId);
    const years = ayRes.data;
    let allSubjects: any[] = [];
    for (const year of years) {
      const subRes = await getSubjects(schoolId, year);
      allSubjects = allSubjects.concat(subRes.data.map((s: any) => ({ ...s, academic_year: year })));
    }
    setFilteredSubjects(allSubjects);
    setViewLevel("subjects");
  };

  const handleSubjectClick = async (subjectId: string, academicYear: string) => {
    setSelectedSubject(subjectId);
    setSelectedAcademicYear(academicYear);
    const res = await getBatches(selectedSchool!, academicYear, subjectId);
    setFilteredBatches(res.data);
    setViewLevel("batches");
  };

  const handleBatchClick = async (batchId: string) => {
    setShortcutMode(false);
    setSelectedBatch(batchId);
    const res = await getStudents(selectedSchool!, selectedAcademicYear!, selectedSubject!, batchId);
    setFilteredStudents(res.data);
    setViewLevel("students");
  };

  const handleBack = () => {
    if (viewLevel === "students" && shortcutMode) { setShortcutMode(false); setViewLevel("overview"); }
    else if (viewLevel === "organizations") setViewLevel("overview");
    else if (viewLevel === "labs") setViewLevel("organizations");
    else if (viewLevel === "schools") setViewLevel("labs");
    else if (viewLevel === "subjects") setViewLevel("schools");
    else if (viewLevel === "batches") setViewLevel("subjects");
    else if (viewLevel === "students") setViewLevel("batches");
  };

  const getBreadcrumb = () => {
    const crumbs = ["Platform"];
    if (viewLevel === "students" && shortcutMode) crumbs.push("Students");
    else if (viewLevel === "organizations") crumbs.push("Organizations");
    else if (viewLevel === "labs") crumbs.push("Organizations", orgs.find(o => o.org_id === selectedOrg)?.org_name || selectedOrg!, "Labs");
    else if (viewLevel === "schools") crumbs.push("Organizations", orgs.find(o => o.org_id === selectedOrg)?.org_name || selectedOrg!, "Labs", filteredLabs.find(l => l.lab_id === selectedLab)?.lab_name || selectedLab!, "Schools");
    else if (viewLevel === "subjects") crumbs.push("Organizations", orgs.find(o => o.org_id === selectedOrg)?.org_name || selectedOrg!, "Labs", filteredLabs.find(l => l.lab_id === selectedLab)?.lab_name || selectedLab!, "Schools", filteredSchools.find(s => s.school_id === selectedSchool)?.school_name || selectedSchool!, "Subjects");
    else if (viewLevel === "batches") crumbs.push("Organizations", orgs.find(o => o.org_id === selectedOrg)?.org_name || selectedOrg!, "Labs", filteredLabs.find(l => l.lab_id === selectedLab)?.lab_name || selectedLab!, "Schools", filteredSchools.find(s => s.school_id === selectedSchool)?.school_name || selectedSchool!, "Subjects", filteredSubjects.find(s => s.subject_id === selectedSubject)?.subject_name || selectedSubject!, "Batches");
    else if (viewLevel === "students") crumbs.push("Organizations", orgs.find(o => o.org_id === selectedOrg)?.org_name || selectedOrg!, "Labs", filteredLabs.find(l => l.lab_id === selectedLab)?.lab_name || selectedLab!, "Schools", filteredSchools.find(s => s.school_id === selectedSchool)?.school_name || selectedSchool!, "Subjects", filteredSubjects.find(s => s.subject_id === selectedSubject)?.subject_name || selectedSubject!, "Batches", filteredBatches.find(b => b.batch_id === selectedBatch)?.batch_name || selectedBatch!, "Students");
    return crumbs;
  };

  const [importing, setImporting] = useState(false);
  const [skipErrors, setSkipErrors] = useState(false); // false = all-or-nothing, true = import the valid rows
  const [rubricUploading, setRubricUploading] = useState(false);
  const [rubricMsg, setRubricMsg] = useState("");
  const [importResults, setImportResults] = useState<any>(null);
  const [importSkipped, setImportSkipped] = useState<string[]>([]);
  const [importErrors, setImportErrors] = useState<string[]>([]);
  const [importGeneratedIds, setImportGeneratedIds] = useState<string[]>([]);
  const [stats, setStats] = useState<any>(null);

  // Student edit modal
  const [editingStudent, setEditingStudent] = useState<any>(null);
  const [editForm, setEditForm] = useState({ student_name: "", school_id: "", academic_year: "", subject_id: "", batch_id: "" });

  // Generic entity edit modal
  const [editingEntity, setEditingEntity] = useState<{ type: string; id: string; data: any } | null>(null);

  // Drill-down state
  const [viewLevel, setViewLevel] = useState<"overview" | "organizations" | "labs" | "schools" | "subjects" | "batches" | "students">("overview");
  const [selectedOrg, setSelectedOrg] = useState<string | null>(null);
  const [selectedLab, setSelectedLab] = useState<string | null>(null);
  const [selectedSchool, setSelectedSchool] = useState<string | null>(null);
  const [selectedSubject, setSelectedSubject] = useState<string | null>(null);
  const [selectedBatch, setSelectedBatch] = useState<string | null>(null);
  const [selectedAcademicYear, setSelectedAcademicYear] = useState<string | null>(null);

  const [filteredLabs, setFilteredLabs] = useState<any[]>([]);
  const [filteredSchools, setFilteredSchools] = useState<any[]>([]);
  const [filteredSubjects, setFilteredSubjects] = useState<any[]>([]);
  const [filteredBatches, setFilteredBatches] = useState<any[]>([]);
  const [filteredStudents, setFilteredStudents] = useState<any[]>([]);


  const handleBulkImport = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    e.target.value = ""; // Reset input so same file can be uploaded again
    setImportResults(null);
    setImportSkipped([]);
    setImportErrors([]);
    setImportGeneratedIds([]);
    const formData = new FormData();
    formData.append("file", file);
    setImporting(true);
    try {
      const res = await bulkImport(formData, skipErrors);
      if (res.data.error) {
        // Nothing was imported (unreadable file, or all-or-nothing and some rows are wrong): show every problem
        setImportErrors([res.data.error, ...(res.data.errors || [])]);
      } else {
        const rowErrors: string[] = res.data.errors || [];
        setImportResults(res.data.imported);
        setImportSkipped(res.data.skipped || []);
        setImportErrors(rowErrors);
        setImportGeneratedIds(res.data.generated_ids || []);
        refreshAll();
        if (rowErrors.length > 0) showSuccess(`Imported with ${rowErrors.length} row(s) skipped — see below`, "error");
        else showSuccess("Import complete!");
      }
    } catch (err) {
      const detail = isAxiosError(err) ? err.response?.data?.detail : undefined;
      setImportErrors([typeof detail === "string" ? detail : "Import failed — check your file format!"]);
    }
    setImporting(false);
  };

  const refreshAll = () => {
    getAllOrgs().then((res) => setOrgs(res.data));
    getAllLabs().then((res) => setLabs(res.data));
    getAllSchools().then((res) => setSchools(res.data));
    getAllSubjects().then((res) => setSubjects(res.data));
    getAllBatches().then((res) => setBatches(res.data));
    loadStudents(studentFilters, studentPage);
    if (shortcutMode) loadShortcutStudents(shortcutPage);
    getStats().then((res) => setStats(res.data));
};

  // One page of students from the server (the full list can be thousands of rows)
  const loadStudents = async (filters: any, page: number) => {
      const res = await getAllStudents({ ...filters, page, limit: STUDENT_PAGE_SIZE });
      if (res.data.students.length === 0 && page > 1) {
          // e.g. the last student of the last page was deleted: step back one page
          return loadStudents(filters, page - 1);
      }
      setStudents(res.data.students);
      setStudentTotal(res.data.total);
      setStudentPages(res.data.pages);
      setStudentPage(res.data.page);
  };

  const fetchFilteredStudents = (filters: any) => {
      loadStudents(filters, 1);
      if (filters.school_id && filters.academic_year && filters.subject_id) {
          getAllBatches({ school_id: filters.school_id, academic_year: filters.academic_year, subject_id: filters.subject_id })
              .then((res) => setBatches(res.data));
      }
  };
  useEffect(() => { refreshAll(); }, []);

  const handleAddOrg = async () => {
    if (!orgForm.org_name) { showSuccess("Please enter organization name!", "error"); return; }
    try {
      await addOrg({ org_name: orgForm.org_name });
      refreshAll();
      setOrgForm({ org_id: "", org_name: "" });
      showSuccess("Organization added successfully!");
    } catch (err: any) {
      showSuccess(err?.response?.data?.detail || "Failed to add organization", "error");
    }
  };

  const handleAddLab = async () => {
    if (!labForm.lab_name || !labForm.org_id) { showSuccess("Please fill in all fields!", "error"); return; }
    try {
      await addLab({ lab_name: labForm.lab_name, org_id: labForm.org_id });
      refreshAll();
      setLabForm({ lab_id: "", lab_name: "", org_id: "" });
      showSuccess("Lab added successfully!");
    } catch (err: any) {
      showSuccess(err?.response?.data?.detail || "Failed to add lab", "error");
    }
  };

  const handleAddSchool = async () => {
    if (!schoolForm.school_name || !schoolForm.lab_id || !schoolForm.medium) { showSuccess("Please fill in all fields!", "error"); return; }
    try {
      await addSchool({ school_name: schoolForm.school_name, lab_id: schoolForm.lab_id, medium: schoolForm.medium });
      refreshAll();
      setSchoolForm({ school_id: "", school_name: "", lab_id: "", medium: "" });
      showSuccess("School added successfully!");
    } catch (err: any) {
      showSuccess(err?.response?.data?.detail || "Failed to add school", "error");
    }
  };

  const handleAddSubject = async () => {
    if (!subjectForm.subject_name || !subjectForm.school_id || !subjectForm.academic_year) { showSuccess("Please fill in all fields!", "error"); return; }
    try {
      await addSubject({ subject_name: subjectForm.subject_name, school_id: subjectForm.school_id, academic_year: subjectForm.academic_year });
      refreshAll();
      setSubjectForm({ subject_id: "", subject_name: "", school_id: "", academic_year: "" });
      showSuccess("Subject added successfully!");
    } catch (err: any) {
      showSuccess(err?.response?.data?.detail || "Failed to add subject", "error");
    }
  };

  const handleAddBatch = async () => {
    if (!batchForm.batch_name || !batchForm.school_id || !batchForm.subject_id || !batchForm.academic_year) { showSuccess("Please fill in all fields!", "error"); return; }
    try {
      await addBatch({ batch_name: batchForm.batch_name, school_id: batchForm.school_id, subject_id: batchForm.subject_id, academic_year: batchForm.academic_year });
      refreshAll();
      setBatchForm({ batch_id: "", batch_name: "", school_id: "", subject_id: "", academic_year: "" });
      showSuccess("Batch added successfully!");
    } catch (err: any) {
      showSuccess(err?.response?.data?.detail || "Failed to add batch", "error");
    }
  };

  const handleAddStudent = async () => {
    if (!studentForm.student_name || !studentForm.school_id || !studentForm.academic_year || !studentForm.subject_id || !studentForm.batch_id) {
      showSuccess("Please fill in all fields!", "error"); return;
    }
    try {
      const res = await addStudent({ student_name: studentForm.student_name, school_id: studentForm.school_id, academic_year: studentForm.academic_year, subject_id: studentForm.subject_id, batch_id: studentForm.batch_id });
      refreshAll();
      const generatedId = res.data.student_id || "";
      setStudentForm({ student_id: "", student_name: "", school_id: "", academic_year: "", subject_id: "", batch_id: "" });
      showSuccess(generatedId ? `Student added! ID: ${generatedId}` : "Student added successfully!");
    } catch (err: any) {
      showSuccess(err?.response?.data?.detail || "Failed to add student", "error");
    }
  };

  // Cascading filters for student and batch forms
  const filteredSubjectsForBatch = subjects.filter(
    s => (!batchForm.school_id || s.school_id === batchForm.school_id) &&
         (!batchForm.academic_year || s.academic_year === batchForm.academic_year)
  );
  const filteredSubjectsForStudent = subjects.filter(
    s => (!studentForm.school_id || s.school_id === studentForm.school_id) &&
         (!studentForm.academic_year || s.academic_year === studentForm.academic_year)
  );
  const filteredBatchesForStudent = batches.filter(
    b => (!studentForm.school_id || b.school_id === studentForm.school_id) &&
         (!studentForm.subject_id || b.subject_id === studentForm.subject_id) &&
         (!studentForm.academic_year || b.academic_year === studentForm.academic_year)
  );

  const handleEditStudent = (student: any) => {
    setEditingStudent(student);
    setEditForm({
      student_name: student.student_name,
      school_id: student.school_id,
      academic_year: student.academic_year,
      subject_id: student.subject_id,
      batch_id: student.batch_id,
    });
  };

  const handleSaveEdit = async () => {
    if (!editingStudent) return;
    try {
      await updateStudent(editingStudent.student_id, editForm);
      showSuccess("Student updated successfully!");
      setEditingStudent(null);
      refreshAll();
    } catch (err: any) {
      showSuccess(err.response?.data?.detail || "Update failed!", "error");
    }
  };

  const handleEditEntity = (type: string, id: string, data: any) => {
    setEditingEntity({ type, id, data: { ...data } });
  };

  const handleSaveEntityEdit = async () => {
    if (!editingEntity) return;
    try {
      const { type, id, data } = editingEntity;
      if (type === "organizations") await updateOrg(id, { org_name: data.org_name });
      else if (type === "labs") await updateLab(id, { lab_name: data.lab_name, org_id: data.org_id });
      else if (type === "schools") await updateSchool(id, { school_name: data.school_name, lab_id: data.lab_id, medium: data.medium });
      else if (type === "subjects") await updateSubject(id, { subject_name: data.subject_name });
      else if (type === "batches") await updateBatch(id, { batch_name: data.batch_name });
      showSuccess(`${type.slice(0, -1).charAt(0).toUpperCase() + type.slice(1, -1)} updated successfully!`);
      setEditingEntity(null);
      refreshAll();
    } catch (err: any) {
      showSuccess(err.response?.data?.detail || "Update failed!", "error");
    }
  };

  const handleDelete = async (type: string, id: string) => {
    const cascadeWarnings: Record<string, string> = {
      organizations: "This will also delete all labs, schools, subjects, batches, students, and reports under this organization.",
      labs: "This will also delete all schools, subjects, batches, students, and reports under this lab.",
      schools: "This will also delete all subjects, batches, students, and reports under this school.",
      subjects: "This will also delete all batches, students, and reports under this subject.",
      batches: "This will also delete all students and reports in this batch.",
      students: "This will also delete all reports for this student.",
    };
    if (!confirm(`Are you sure?\n\n${cascadeWarnings[type] || ""}`)) return;
    try {
      if (type === "organizations") await deleteOrg(id);
      if (type === "labs") await deleteLab(id);
      if (type === "schools") await deleteSchool(id);
      if (type === "subjects") await deleteSubject(id);
      if (type === "batches") await deleteBatch(id);
      if (type === "students") await deleteStudent(id);
      refreshAll();
      showSuccess("Deleted successfully!");
    } catch (err: any) {
      showSuccess(err.response?.data?.detail || "Delete failed!", "error");
    }
  };

  const inputClass = "w-full border border-gray-200 rounded-xl px-4 py-3 text-gray-800 bg-white focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-transparent transition text-sm";
  const tabs = ["organizations", "labs", "schools", "subjects", "batches", "students"];

  // Group students by batch
  const studentsByBatch = batches.map((batch) => ({
    ...batch,
    students: students.filter((s) => s.batch_id === batch.batch_id),
  })).filter((b) => studentPages <= 1 || b.students.length > 0); // when paged, hide batches that have no rows on this page

  return (
    <main className="min-h-screen bg-gray-50">

      {/* Header */}
      <div className="bg-white border-b border-gray-200 px-6 py-4 flex items-center justify-between">
        <div className="flex items-center gap-3">
          <div className="w-8 h-8 rounded-lg bg-green-600 flex items-center justify-center">
            <svg width="16" height="16" fill="none" viewBox="0 0 24 24">
              <path d="M12 4v16m8-8H4" stroke="white" strokeWidth="2.5" strokeLinecap="round"/>
            </svg>
          </div>
          <span className="font-bold text-gray-900 text-base sm:text-lg">Admin</span>
        </div>
        <div className="flex items-center gap-2 sm:gap-4">
          <Link href="/reports" className="text-xs sm:text-sm text-blue-600 font-semibold hover:text-blue-700 transition">View Reports</Link>
          <Link href="/users" className="text-xs sm:text-sm text-gray-500 hover:text-blue-600 transition">Users</Link>
          <button onClick={() => { logout().finally(() => router.push("/login")); }} className="text-xs sm:text-sm text-red-400 hover:text-red-600 font-semibold transition">Logout</button>
          <Link href="/teacher" className="text-xs sm:text-sm text-gray-500 hover:text-blue-600 transition">Teacher</Link>
        </div>
      </div>

      <div className="max-w-4xl mx-auto px-4 sm:px-6 py-6 sm:py-10">
        <h2 className="text-xl sm:text-2xl font-bold text-gray-900 mb-1">Master Data Management</h2>
        <p className="text-gray-500 mb-6 sm:mb-8 text-sm">Add and manage organizations, labs, schools, subjects, batches and students.</p>

        {successMsg && (
          <div className={`mb-6 px-4 py-3 rounded-xl text-sm font-medium border ${successType === "error" ? "bg-red-50 border-red-200 text-red-700" : "bg-green-50 border-green-200 text-green-700"}`}>
            {successMsg}
          </div>
        )}

        {/* Import Cards Row */}
        <div className="mb-6 grid grid-cols-1 md:grid-cols-2 gap-4">

          {/* Bulk Import */}
          <div className="bg-white border border-gray-200 rounded-2xl p-5 flex items-center justify-between">
            <div>
              <h3 className="font-bold text-gray-900 text-sm">Bulk Import</h3>
              <p className="text-gray-400 text-xs mt-0.5">Upload students via Excel template</p>
              <label className="flex items-center gap-1.5 mt-1.5 text-xs text-gray-500 cursor-pointer select-none" title="Off: if any row has a problem, nothing is imported and you can fix the file and upload it again. On: rows without problems are imported and the others are listed.">
                <input type="checkbox" checked={skipErrors} onChange={(e) => setSkipErrors(e.target.checked)} disabled={importing} />
                Skip bad rows and import the rest
              </label>
            </div>
            <div className="flex items-center gap-2">
              <button
                onClick={async () => {
                  const res = await downloadTemplate();
                  const url = window.URL.createObjectURL(new Blob([res.data]));
                  const link = document.createElement("a");
                  link.href = url;
                  link.download = "student_import_template.xlsx";
                  link.click();
                }}
                className="text-xs text-gray-400 hover:text-blue-600 font-semibold transition"
              >
                Template
              </button>
              <label className={`cursor-pointer px-4 py-2 rounded-xl text-sm font-bold text-white transition ${importing ? "bg-gray-400" : "bg-blue-600 hover:bg-blue-700"}`}>
                {importing ? "Importing..." : "Upload"}
                <input type="file" accept=".xlsx" className="hidden" onChange={handleBulkImport} disabled={importing} />
              </label>
            </div>
          </div>

          {/* Rubric Upload */}
          <div className="bg-white border border-gray-200 rounded-2xl p-5 flex items-center justify-between">
            <div>
              <h3 className="font-bold text-gray-900 text-sm">Rubric Upload</h3>
              <p className="text-gray-400 text-xs mt-0.5">Upload assessment rubric via Excel</p>
              {rubricMsg && (
                <p className={`text-xs mt-1 font-medium ${rubricMsg.includes("success") ? "text-green-600" : "text-red-500"}`}>
                  {rubricMsg}
                </p>
              )}
            </div>
            <div className="flex items-center gap-2">
              <button
                onClick={async () => {
                  const res = await downloadRubricTemplate();
                  const url = window.URL.createObjectURL(new Blob([res.data]));
                  const link = document.createElement("a");
                  link.href = url;
                  link.download = "rubric_template.xlsx";
                  link.click();
                }}
                className="text-xs text-gray-400 hover:text-blue-600 font-semibold transition"
              >
                Template
              </button>
              <label className={`cursor-pointer px-4 py-2 rounded-xl text-sm font-bold text-white transition ${rubricUploading ? "bg-gray-400" : "bg-blue-600 hover:bg-blue-700"}`}>
                {rubricUploading ? "Uploading..." : "Upload"}
                <input
                  type="file"
                  accept=".xlsx"
                  className="hidden"
                  disabled={rubricUploading}
                  onChange={async (e) => {
                    const file = e.target.files?.[0];
                    if (!file) return;
                    e.target.value = "";
                    setRubricUploading(true);
                    setRubricMsg("");
                    const formData = new FormData();
                    formData.append("file", file);
                    try {
                      await uploadRubric(formData);
                      setRubricMsg("Rubric uploaded successfully!");
                    } catch {
                      setRubricMsg("Upload failed — check your file format!");
                    }
                    setRubricUploading(false);
                    setTimeout(() => setRubricMsg(""), 4000);
                  }}
                />
              </label>
            </div>
          </div>

        </div>
        

        {/* Import Results */}
        {(importResults || importErrors.length > 0 || importSkipped.length > 0 || importGeneratedIds.length > 0) && (
          <div className="mb-6 flex flex-col gap-3">

            {/* Success results */}
            {importResults && (
              <div className="bg-green-50 border border-green-200 rounded-2xl p-5">
                <h3 className="font-bold text-green-800 text-sm mb-2">Import Results</h3>
                <div className="flex flex-wrap gap-3">
                  {Object.entries(importResults).map(([key, value]) => (
                    <span key={key} className="bg-green-100 text-green-700 text-xs font-semibold px-3 py-1 rounded-full capitalize">
                      {key}: {value as number} added
                    </span>
                  ))}
                </div>
              </div>
            )}

            {/* Generated Student IDs */}
            {importGeneratedIds.length > 0 && (
              <div className="bg-blue-50 border border-blue-200 rounded-2xl p-5">
                <h3 className="font-bold text-blue-800 text-sm mb-2">Generated Student IDs ({importGeneratedIds.length})</h3>
                <div className="flex flex-col gap-1 max-h-40 overflow-y-auto">
                  {importGeneratedIds.map((entry, i) => (
                    <p key={i} className="text-blue-700 text-xs font-mono">{entry}</p>
                  ))}
                </div>
              </div>
            )}

            {/* Skipped */}
            {importSkipped.length > 0 && (
              <div className="bg-yellow-50 border border-yellow-200 rounded-2xl p-5">
                <h3 className="font-bold text-yellow-800 text-sm mb-2">⚠️ {importSkipped.length} Skipped (Already Exist)</h3>
                <div className="flex flex-col gap-1 max-h-32 overflow-y-auto">
                  {importSkipped.map((msg, i) => (
                    <p key={i} className="text-yellow-700 text-xs">{msg}</p>
                  ))}
                </div>
              </div>
            )}

            {/* Errors */}
            {importErrors.length > 0 && (
              <div className="bg-red-50 border border-red-200 rounded-2xl p-5">
                <h3 className="font-bold text-red-800 text-sm mb-2">❌ {importResults ? `${importErrors.length} row(s) not imported` : "Nothing was imported — fix the problems below and upload again"}</h3>
                <div className="flex flex-col gap-1 max-h-32 overflow-y-auto">
                  {importErrors.map((msg, i) => (
                    <p key={i} className="text-red-700 text-xs">{msg}</p>
                  ))}
                </div>
              </div>
            )}

          </div>
        )}

        {/* Tabs */}
        <div className="mb-6 bg-white border border-gray-200 rounded-xl p-1 overflow-x-auto">
         <div className="flex gap-2 min-w-max"></div>
          {tabs.map((tab) => (
            <button
              key={tab}
              onClick={() => setActiveTab(tab)}
              className={`px-5 py-2 rounded-lg text-sm font-semibold capitalize transition-all duration-200 whitespace-nowrap ${activeTab === tab ? "bg-blue-600 text-white shadow-sm" : "text-gray-500 hover:text-gray-800"}`}
            >
              {tab}
            </button>
          ))}
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-6">

          {/* ADD FORM */}
          <div className="bg-white rounded-2xl shadow-sm border border-gray-200 p-6">
            <h3 className="font-bold text-gray-900 mb-4 text-base capitalize">Add New {activeTab.slice(0, -1)}</h3>

            {activeTab === "organizations" && (
              <div className="flex flex-col gap-3">
                <input className={inputClass} placeholder="Organization Name" value={orgForm.org_name} onChange={(e) => setOrgForm({ ...orgForm, org_name: e.target.value })} />
                <button onClick={handleAddOrg} className="bg-blue-600 hover:bg-blue-700 text-white font-bold py-3 rounded-xl transition text-sm">+ Add Organization</button>
              </div>
            )}

            {activeTab === "labs" && (
              <div className="flex flex-col gap-3">
                <input className={inputClass} placeholder="Lab Name" value={labForm.lab_name} onChange={(e) => setLabForm({ ...labForm, lab_name: e.target.value })} />
                <select className={inputClass} value={labForm.org_id} onChange={(e) => setLabForm({ ...labForm, org_id: e.target.value })}>
                  <option value="">Select Organization</option>
                  {orgs.map((org) => <option key={org.org_id} value={org.org_id}>{org.org_name}</option>)}
                </select>
                <button onClick={handleAddLab} className="bg-blue-600 hover:bg-blue-700 text-white font-bold py-3 rounded-xl transition text-sm">+ Add Lab</button>
              </div>
            )}

            {activeTab === "schools" && (
              <div className="flex flex-col gap-3">
                <input className={inputClass} placeholder="School Name" value={schoolForm.school_name} onChange={(e) => setSchoolForm({ ...schoolForm, school_name: e.target.value })} />
                <select className={inputClass} value={schoolForm.lab_id} onChange={(e) => setSchoolForm({ ...schoolForm, lab_id: e.target.value })}>
                  <option value="">Select Lab</option>
                  {labs.map((lab) => <option key={lab.lab_id} value={lab.lab_id}>{lab.lab_name}</option>)}
                </select>
                <select className={inputClass} value={schoolForm.medium} onChange={(e) => setSchoolForm({ ...schoolForm, medium: e.target.value })}>
                  <option value="">Select Medium</option>
                  <option value="english">English</option>
                  <option value="marathi">Marathi</option>
                  <option value="semi-english">Semi-English</option>
                </select>
                <button onClick={handleAddSchool} className="bg-blue-600 hover:bg-blue-700 text-white font-bold py-3 rounded-xl transition text-sm">+ Add School</button>
              </div>
            )}

            {activeTab === "subjects" && (
              <div className="flex flex-col gap-3">
                <input className={inputClass} placeholder="Subject Name (e.g. IoT, Robotics Foundation)" value={subjectForm.subject_name} onChange={(e) => setSubjectForm({ ...subjectForm, subject_name: e.target.value })} />
                <select className={inputClass} value={subjectForm.school_id} onChange={(e) => setSubjectForm({ ...subjectForm, school_id: e.target.value })}>
                  <option value="">Select School</option>
                  {schools.map((s) => <option key={s.school_id} value={s.school_id}>{s.school_name}</option>)}
                </select>
                <div className="flex gap-2 items-center">
                  <input
                    className={inputClass + " pr-8"}
                    type="number"
                    min="2025"
                    max="2099"
                    placeholder="Start year (e.g. 2025)"
                    value={subjectForm.academic_year ? subjectForm.academic_year.split("-")[0] : ""}
                    onChange={(e) => {
                      const y = e.target.value;
                      if (y.length <= 4) {
                        const formatted = y.length === 4 ? `${y}-${String(Number(y) + 1).slice(2)}` : "";
                        setSubjectForm({ ...subjectForm, academic_year: formatted });
                      }
                    }}
                  />
                  {subjectForm.academic_year && (
                    <span className="text-sm font-bold text-blue-600 whitespace-nowrap">{subjectForm.academic_year}</span>
                  )}
                </div>
                <p className="text-xs text-gray-400">ID will be auto-generated from the subject name, school, and year</p>
                <button onClick={handleAddSubject} className="bg-blue-600 hover:bg-blue-700 text-white font-bold py-3 rounded-xl transition text-sm">+ Add Subject</button>
              </div>
            )}

            {activeTab === "batches" && (
              <div className="flex flex-col gap-3">
                <input className={inputClass} placeholder="Batch Name (e.g. IoT_2025_G7A_B1)" value={batchForm.batch_name} onChange={(e) => setBatchForm({ ...batchForm, batch_name: e.target.value })} />
                <select className={inputClass} value={batchForm.school_id} onChange={(e) => setBatchForm({ ...batchForm, school_id: e.target.value, subject_id: "", academic_year: "" })}>
                  <option value="">Select School</option>
                  {schools.map((s) => <option key={s.school_id} value={s.school_id}>{s.school_name}</option>)}
                </select>
                <select className={inputClass} value={batchForm.academic_year} onChange={(e) => setBatchForm({ ...batchForm, academic_year: e.target.value, subject_id: "" })} disabled={!batchForm.school_id}>
                  <option value="">Select Academic Year</option>
                  {[...new Set(subjects.filter(s => s.school_id === batchForm.school_id).map(s => s.academic_year))].map((year) => (
                    <option key={year} value={year}>{year}</option>
                  ))}
                </select>
                <select className={inputClass} value={batchForm.subject_id} onChange={(e) => setBatchForm({ ...batchForm, subject_id: e.target.value })} disabled={!batchForm.academic_year}>
                  <option value="">Select Subject</option>
                  {filteredSubjectsForBatch.map((s) => <option key={s.subject_id} value={s.subject_id}>{s.subject_name}</option>)}
                </select>
                <p className="text-xs text-gray-400">ID will be auto-generated from the batch name</p>
                <button onClick={handleAddBatch} className="bg-blue-600 hover:bg-blue-700 text-white font-bold py-3 rounded-xl transition text-sm">+ Add Batch</button>
              </div>
            )}

            {activeTab === "students" && (
              <div className="flex flex-col gap-3">
                <input className={inputClass} placeholder="Student Name" value={studentForm.student_name} onChange={(e) => setStudentForm({ ...studentForm, student_name: e.target.value })} />
                <select className={inputClass} value={studentForm.school_id} onChange={(e) => setStudentForm({ ...studentForm, school_id: e.target.value, academic_year: "", subject_id: "", batch_id: "" })}>
                  <option value="">Select School</option>
                  {schools.map((s) => <option key={s.school_id} value={s.school_id}>{s.school_name}</option>)}
                </select>
                <select className={inputClass} value={studentForm.academic_year} onChange={(e) => setStudentForm({ ...studentForm, academic_year: e.target.value, subject_id: "", batch_id: "" })} disabled={!studentForm.school_id}>
                  <option value="">Select Academic Year</option>
                  {[...new Set(subjects.filter(s => s.school_id === studentForm.school_id).map(s => s.academic_year))].map((year) => (
                    <option key={year} value={year}>{year}</option>
                  ))}
                </select>
                <select className={inputClass} value={studentForm.subject_id} onChange={(e) => setStudentForm({ ...studentForm, subject_id: e.target.value, batch_id: "" })} disabled={!studentForm.academic_year}>
                  <option value="">Select Subject</option>
                  {filteredSubjectsForStudent.map((s) => <option key={s.subject_id} value={s.subject_id}>{s.subject_name}</option>)}
                </select>
                <select className={inputClass} value={studentForm.batch_id} onChange={(e) => setStudentForm({ ...studentForm, batch_id: e.target.value })} disabled={!studentForm.subject_id}>
                  <option value="">Select Batch</option>
                  {filteredBatchesForStudent.map((b) => <option key={b.batch_id} value={b.batch_id}>{b.batch_name}</option>)}
                </select>
                <button onClick={handleAddStudent} className="bg-blue-600 hover:bg-blue-700 text-white font-bold py-3 rounded-xl transition text-sm">+ Add Student</button>
              </div>
            )}
          </div>

          {/* DATA TABLE */}
          <div className="bg-white rounded-2xl shadow-sm border border-gray-200 p-6">
            <h3 className="font-bold text-gray-900 mb-4 text-base capitalize">Existing {activeTab}</h3>
            <div className="flex flex-col gap-2 max-h-96 overflow-y-auto">

              {activeTab === "organizations" && orgs.map((org) => (
                <div key={org.org_id} className="bg-gray-50 rounded-xl px-4 py-3 text-sm">
                  <div className="flex items-center justify-between">
                    <div className="flex-1 min-w-0">
                      <p className="font-semibold text-gray-900 truncate">{org.org_name}</p>
                      <p className="text-gray-400 text-xs mt-0.5">{org.org_id}</p>
                    </div>
                    <div className="flex items-center gap-1.5 flex-shrink-0 ml-3">
                      <button onClick={() => handleEditEntity("organizations", org.org_id, { org_name: org.org_name })} className="p-1.5 rounded-lg hover:bg-blue-50 text-gray-400 hover:text-blue-500 transition" title="Edit">
                        <svg width="15" height="15" fill="none" viewBox="0 0 24 24"><path d="M11 4H4a2 2 0 00-2 2v14a2 2 0 002 2h14a2 2 0 002-2v-7" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round"/><path d="M18.5 2.5a2.121 2.121 0 013 3L12 15l-4 1 1-4 9.5-9.5z" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round"/></svg>
                      </button>
                      <button onClick={() => handleDelete("organizations", org.org_id)} className="p-1.5 rounded-lg hover:bg-red-50 text-gray-400 hover:text-red-500 transition" title="Delete">
                        <svg width="15" height="15" fill="none" viewBox="0 0 24 24"><path d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round"/></svg>
                      </button>
                    </div>
                  </div>
                </div>
              ))}

              {activeTab === "labs" && labs.map((lab) => (
                <div key={lab.lab_id} className="bg-gray-50 rounded-xl px-4 py-3 text-sm">
                  <div className="flex items-center justify-between">
                    <div className="flex-1 min-w-0">
                      <p className="font-semibold text-gray-900 truncate">{lab.lab_name}</p>
                      <p className="text-gray-400 text-xs mt-0.5">Org: {lab.org_id} · {lab.lab_id}</p>
                    </div>
                    <div className="flex items-center gap-1.5 flex-shrink-0 ml-3">
                      <button onClick={() => handleEditEntity("labs", lab.lab_id, { lab_name: lab.lab_name, org_id: lab.org_id })} className="p-1.5 rounded-lg hover:bg-blue-50 text-gray-400 hover:text-blue-500 transition" title="Edit">
                        <svg width="15" height="15" fill="none" viewBox="0 0 24 24"><path d="M11 4H4a2 2 0 00-2 2v14a2 2 0 002 2h14a2 2 0 002-2v-7" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round"/><path d="M18.5 2.5a2.121 2.121 0 013 3L12 15l-4 1 1-4 9.5-9.5z" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round"/></svg>
                      </button>
                      <button onClick={() => handleDelete("labs", lab.lab_id)} className="p-1.5 rounded-lg hover:bg-red-50 text-gray-400 hover:text-red-500 transition" title="Delete">
                        <svg width="15" height="15" fill="none" viewBox="0 0 24 24"><path d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round"/></svg>
                      </button>
                    </div>
                  </div>
                </div>
              ))}

              {activeTab === "schools" && schools.map((s) => (
                <div key={s.school_id} className="bg-gray-50 rounded-xl px-4 py-3 text-sm">
                  <div className="flex items-center justify-between">
                    <div className="flex-1 min-w-0">
                      <p className="font-semibold text-gray-900 truncate">{s.school_name}</p>
                      <p className="text-gray-400 text-xs mt-0.5 capitalize">{s.medium} · Lab: {s.lab_id}</p>
                    </div>
                    <div className="flex items-center gap-1.5 flex-shrink-0 ml-3">
                      <button onClick={() => handleEditEntity("schools", s.school_id, { school_name: s.school_name, lab_id: s.lab_id, medium: s.medium })} className="p-1.5 rounded-lg hover:bg-blue-50 text-gray-400 hover:text-blue-500 transition" title="Edit">
                        <svg width="15" height="15" fill="none" viewBox="0 0 24 24"><path d="M11 4H4a2 2 0 00-2 2v14a2 2 0 002 2h14a2 2 0 002-2v-7" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round"/><path d="M18.5 2.5a2.121 2.121 0 013 3L12 15l-4 1 1-4 9.5-9.5z" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round"/></svg>
                      </button>
                      <button onClick={() => handleDelete("schools", s.school_id)} className="p-1.5 rounded-lg hover:bg-red-50 text-gray-400 hover:text-red-500 transition" title="Delete">
                        <svg width="15" height="15" fill="none" viewBox="0 0 24 24"><path d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round"/></svg>
                      </button>
                    </div>
                  </div>
                </div>
              ))}

              {activeTab === "subjects" && subjects.map((s) => (
                <div key={s.subject_id} className="bg-gray-50 rounded-xl px-4 py-3 text-sm">
                  <div className="flex items-center justify-between">
                    <div className="flex-1 min-w-0">
                      <p className="font-semibold text-gray-900 truncate capitalize">{s.subject_name}</p>
                      <p className="text-gray-400 text-xs mt-0.5">{s.school_id} · {s.academic_year}</p>
                    </div>
                    <div className="flex items-center gap-1.5 flex-shrink-0 ml-3">
                      <button onClick={() => handleEditEntity("subjects", s.subject_id, { subject_name: s.subject_name })} className="p-1.5 rounded-lg hover:bg-blue-50 text-gray-400 hover:text-blue-500 transition" title="Edit">
                        <svg width="15" height="15" fill="none" viewBox="0 0 24 24"><path d="M11 4H4a2 2 0 00-2 2v14a2 2 0 002 2h14a2 2 0 002-2v-7" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round"/><path d="M18.5 2.5a2.121 2.121 0 013 3L12 15l-4 1 1-4 9.5-9.5z" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round"/></svg>
                      </button>
                      <button onClick={() => handleDelete("subjects", s.subject_id)} className="p-1.5 rounded-lg hover:bg-red-50 text-gray-400 hover:text-red-500 transition" title="Delete">
                        <svg width="15" height="15" fill="none" viewBox="0 0 24 24"><path d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round"/></svg>
                      </button>
                    </div>
                  </div>
                </div>
              ))}

              {activeTab === "batches" && batches.map((b) => (
                <div key={b.batch_id} className="bg-gray-50 rounded-xl px-4 py-3 text-sm">
                  <div className="flex items-center justify-between">
                    <div className="flex-1 min-w-0">
                      <p className="font-semibold text-gray-900 truncate">{b.batch_name}</p>
                      <p className="text-gray-400 text-xs mt-0.5">{b.school_id} · {b.subject_id} · {b.academic_year}</p>
                    </div>
                    <div className="flex items-center gap-1.5 flex-shrink-0 ml-3">
                      <button onClick={() => handleEditEntity("batches", b.batch_id, { batch_name: b.batch_name })} className="p-1.5 rounded-lg hover:bg-blue-50 text-gray-400 hover:text-blue-500 transition" title="Edit">
                        <svg width="15" height="15" fill="none" viewBox="0 0 24 24"><path d="M11 4H4a2 2 0 00-2 2v14a2 2 0 002 2h14a2 2 0 002-2v-7" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round"/><path d="M18.5 2.5a2.121 2.121 0 013 3L12 15l-4 1 1-4 9.5-9.5z" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round"/></svg>
                      </button>
                      <button onClick={() => handleDelete("batches", b.batch_id)} className="p-1.5 rounded-lg hover:bg-red-50 text-gray-400 hover:text-red-500 transition" title="Delete">
                        <svg width="15" height="15" fill="none" viewBox="0 0 24 24"><path d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round"/></svg>
                      </button>
                    </div>
                  </div>
                </div>
              ))}

              {activeTab === "students" && (
                <div className="flex flex-col gap-3">
                  {/* Filters */}
                 
                  <div className="flex flex-col gap-2">
                    <select
                      className={inputClass}
                      value={studentFilters.org_id || ""}
                      onChange={(e) => {
                        const newFilters = { ...studentFilters, org_id: e.target.value, lab_id: "", school_id: "", subject_id: "", batch_id: "" };
                        setStudentFilters(newFilters);
                        fetchFilteredStudents(newFilters);
                      }}
                    >
                      <option value="">All Organizations</option>
                      {orgs.map((o) => <option key={o.org_id} value={o.org_id}>{o.org_name}</option>)}
                    </select>

                    <select
                      className={inputClass}
                      value={studentFilters.lab_id || ""}
                      onChange={(e) => {
                        const newFilters = { ...studentFilters, lab_id: e.target.value, school_id: "", subject_id: "", batch_id: "" };
                        setStudentFilters(newFilters);
                        fetchFilteredStudents(newFilters);
                      }}
                    >
                      <option value="">All Labs</option>
                      {labs.filter((l) => !studentFilters.org_id || l.org_id === studentFilters.org_id).map((l) => 
                        <option key={l.lab_id} value={l.lab_id}>{l.lab_name}</option>
                      )}
                    </select>

                    <select
                      className={inputClass}
                      value={studentFilters.school_id}
                      onChange={(e) => {
                        const newFilters = { ...studentFilters, school_id: e.target.value, subject_id: "", batch_id: "" };
                        setStudentFilters(newFilters);
                        fetchFilteredStudents(newFilters);
                      }}
                    >
                      <option value="">All Schools</option>
                      {schools.filter((s) => !studentFilters.lab_id || s.lab_id === studentFilters.lab_id).map((s) => 
                        <option key={s.school_id} value={s.school_id}>{s.school_name}</option>
                      )}
                    </select>

                    <select
                      className={inputClass}
                      value={studentFilters.academic_year}
                      onChange={(e) => {
                        const newFilters = { ...studentFilters, academic_year: e.target.value };
                        setStudentFilters(newFilters);
                        fetchFilteredStudents(newFilters);
                      }}
                    >
                      <option value="">All Academic Years</option>
                      {[...new Set(subjects.map((s) => s.academic_year))].map((year) => (
                        <option key={year} value={year}>{year}</option>
                      ))}
                    </select>

                    <select
                      className={inputClass}
                      value={studentFilters.subject_id}
                      onChange={(e) => {
                        const newFilters = { ...studentFilters, subject_id: e.target.value, batch_id: "" };
                        setStudentFilters(newFilters);
                        fetchFilteredStudents(newFilters);
                      }}
                    >
                      <option value="">All Subjects</option>
                      {subjects.filter((s) => !studentFilters.school_id || s.school_id === studentFilters.school_id).map((s) => 
                        <option key={s.subject_id} value={s.subject_id}>{s.subject_name}</option>
                      )}
                    </select>

                    <select
                      className={inputClass}
                      value={studentFilters.batch_id}
                      onChange={(e) => {
                        const newFilters = { ...studentFilters, batch_id: e.target.value };
                        setStudentFilters(newFilters);
                        fetchFilteredStudents(newFilters);
                      }}
                    >
                      <option value="">All Batches</option>
                      {batches.filter((b) => !studentFilters.school_id || b.school_id === studentFilters.school_id).map((b) => 
                        <option key={b.batch_id} value={b.batch_id}>{b.batch_name}</option>
                      )}
                    </select>

                    <input
                      type="search"
                      className={inputClass}
                      placeholder="Search student name"
                      value={studentFilters.search}
                      onChange={(e) => {
                        const newFilters = { ...studentFilters, search: e.target.value };
                        setStudentFilters(newFilters);
                        if (searchTimer.current) clearTimeout(searchTimer.current);
                        searchTimer.current = setTimeout(() => fetchFilteredStudents(newFilters), 300);
                      }}
                    />
                  </div>

                  {!studentFilters.org_id ? (
                    <div className="text-center py-8">
                      <p className="text-gray-400 text-sm">Select an organization to view students</p>
                    </div>
                  ) : (
                    <>
                      {/* Student count */}
                      <p className="text-xs text-gray-400">{studentTotal} student{studentTotal !== 1 ? "s" : ""} found{studentPages > 1 ? ` · page ${studentPage} of ${studentPages}` : ""}</p>

                      {/* Students list grouped by batch */}
                      {studentsByBatch.filter(batch =>
                        !studentFilters.batch_id || batch.batch_id === studentFilters.batch_id
                      ).map((batch) => (
                        <div key={batch.batch_id} className="mb-2">
                          <p className="text-xs font-bold text-blue-600 uppercase mb-1 px-1">
                            {batch.batch_name} — {batch.school_id}
                          </p>
                          {batch.students.length === 0 ? (
                            <p className="text-gray-400 text-xs px-4">No students in this batch</p>
                          ) : (
                            batch.students.map((s: any) => (
                              <div key={s.student_id} className="flex flex-col sm:flex-row justify-between sm:items-center bg-gray-50 rounded-xl px-4 py-3 text-sm mb-1 gap-2">
                                <div className="min-w-0">
                                  <p className="font-medium text-gray-800 truncate">{s.student_name}</p>
                                  <p className="text-gray-400 text-xs truncate">{s.student_id} · {s.school_id} · {s.academic_year}</p>
                                </div>
                                <div className="flex items-center gap-2 flex-shrink-0">
                                  <button onClick={() => handleEditStudent(s)} className="text-blue-500 hover:text-blue-700 text-xs font-semibold transition">Edit</button>
                                  <button onClick={() => handleDelete("students", s.student_id)} className="text-red-400 hover:text-red-600 text-xs font-semibold transition">Delete</button>
                                </div>
                              </div>
                            ))
                          )}
                        </div>
                      ))}

                      {studentPages > 1 && (
                        <div className="flex items-center justify-center gap-3 pt-2">
                          <button
                            onClick={() => loadStudents(studentFilters, studentPage - 1)}
                            disabled={studentPage <= 1}
                            className="px-3 py-1.5 text-xs font-semibold rounded-lg border border-gray-200 text-gray-600 hover:bg-gray-50 disabled:opacity-40 disabled:cursor-not-allowed"
                          >Previous</button>
                          <span className="text-xs text-gray-500">Page {studentPage} of {studentPages}</span>
                          <button
                            onClick={() => loadStudents(studentFilters, studentPage + 1)}
                            disabled={studentPage >= studentPages}
                            className="px-3 py-1.5 text-xs font-semibold rounded-lg border border-gray-200 text-gray-600 hover:bg-gray-50 disabled:opacity-40 disabled:cursor-not-allowed"
                          >Next</button>
                        </div>
                      )}
                    </>
                  )}
                </div>
              )}

            </div>
          </div>
        </div>
        {/* Analytics */}
        {stats && (
          <div className="mt-10">
            {viewLevel === "overview" ? (
              <>
                <div className="flex items-center gap-3 mb-5">
                  <div className="w-9 h-9 rounded-xl bg-blue-100 flex items-center justify-center">
                    <svg width="18" height="18" fill="none" viewBox="0 0 24 24"><path d="M3 13h2v8H3v-8zm4-4h2v12H7V9zm4-4h2v16h-2V5zm4 6h2v10h-2V11zm4-2h2v12h-2V9z" fill="#2563eb"/></svg>
                  </div>
                  <div>
                    <h2 className="text-lg font-bold text-gray-900">Platform Overview</h2>
                    <p className="text-gray-400 text-xs">Click any card to drill down</p>
                  </div>
                </div>
                <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-3">
                  {[
                    { label: "Organizations", value: stats.organizations, icon: "M19 21V5a2 2 0 00-2-2H7a2 2 0 00-2 2v16m14 0H5m14 0h2m-16 0H3m2-7h2m4 0h2m4 0h2M9 7h2m4 0h2", color: "bg-blue-100 text-blue-600", accent: "bg-blue-500", level: "organizations" },
                    { label: "Labs", value: stats.labs, icon: "M9.75 17L9 20l-1 1h8l-1-1-.75-3M3 13h18M5 17h14a2 2 0 002-2V5a2 2 0 00-2-2H5a2 2 0 00-2 2v10a2 2 0 002 2z", color: "bg-indigo-100 text-indigo-600", accent: "bg-indigo-500", level: "labs" },
                    { label: "Schools", value: stats.schools, icon: "M12 14l9-5-9-5-9 5 9 5zm0 0l6.16-3.422a12.083 12.083 0 01.665 6.479A11.952 11.952 0 0012 20.055a11.952 11.952 0 00-6.824-2.998 12.078 12.078 0 01.665-6.479L12 14z", color: "bg-violet-100 text-violet-600", accent: "bg-violet-500", level: "schools" },
                    { label: "Subjects", value: stats.subjects, icon: "M12 6.253v13m0-13C10.832 5.477 9.246 5 7.5 5S4.168 5.477 3 6.253v13C4.168 18.477 5.754 18 7.5 18s3.332.477 4.5 1.253m0-13C13.168 5.477 14.754 5 16.5 5c1.747 0 3.332.477 4.5 1.253v13C19.832 18.477 18.247 18 16.5 18c-1.746 0-3.332.477-4.5 1.253", color: "bg-purple-100 text-purple-600", accent: "bg-purple-500", level: "subjects" },
                    { label: "Batches", value: stats.batches, icon: "M19 11H5m14 0a2 2 0 012 2v6a2 2 0 01-2 2H5a2 2 0 01-2-2v-6a2 2 0 012-2m14 0V9a2 2 0 00-2-2M5 11V9a2 2 0 012-2m0 0V5a2 2 0 012-2h6a2 2 0 012 2v2M7 7h10", color: "bg-pink-100 text-pink-600", accent: "bg-pink-500", level: "batches" },
                    { label: "Students", value: stats.students, icon: "M17 20h5v-2a3 3 0 00-5.356-1.857M17 20H7m10 0v-2c0-.656-.126-1.283-.356-1.857M7 20H2v-2a3 3 0 015.356-1.857M7 20v-2c0-.656.126-1.283.356-1.857m0 0a5.002 5.002 0 019.288 0M15 7a3 3 0 11-6 0 3 3 0 016 0z", color: "bg-emerald-100 text-emerald-600", accent: "bg-emerald-500", level: "students" },
                  ].map((item) => (
                    <button
                      key={item.label}
                      onClick={() => handleOverviewClick(item.level)}
                      className="bg-white rounded-2xl border border-gray-200 p-4 flex flex-col items-center gap-2.5 hover:shadow-md hover:-translate-y-0.5 hover:border-gray-300 transition-all duration-200 cursor-pointer"
                    >
                      <div className={`w-10 h-10 rounded-xl ${item.color} flex items-center justify-center`}>
                        <svg width="18" height="18" fill="none" viewBox="0 0 24 24"><path d={item.icon} stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round"/></svg>
                      </div>
                      <p className="text-2xl sm:text-3xl font-bold text-gray-900">{item.value.toLocaleString()}</p>
                      <p className="text-xs text-gray-500 font-medium">{item.label}</p>
                    </button>
                  ))}
                </div>
              </>
            ) : (
              <>
                <div className="flex items-center gap-2 mb-4">
                  <button onClick={handleBack} className="text-blue-600 hover:text-blue-700 font-semibold">← Back</button>
                  <div className="flex items-center gap-1 text-sm text-gray-500 overflow-x-auto max-w-xs md:max-w-lg scrollbar-none">
                    {getBreadcrumb().map((crumb, i) => (
                      <span key={i} className="flex items-center gap-1 whitespace-nowrap">
                        {i > 0 && <span className="text-gray-300">/</span>}
                        <span className={`${i === getBreadcrumb().length - 1 ? "text-gray-800 font-semibold" : "text-gray-400"} max-w-[120px] truncate inline-block`}>
                          {crumb}
                        </span>
                      </span>
                    ))}
                  </div>
                </div>
                <div className="bg-white rounded-2xl shadow-sm border border-gray-200 p-6">
                  <h3 className="font-bold text-gray-900 mb-4 text-base capitalize">{
                    viewLevel === "organizations" ? "Organizations" :
                    viewLevel === "labs" ? "Labs" :
                    viewLevel === "schools" ? "Schools" :
                    viewLevel === "subjects" ? "Subjects" :
                    viewLevel === "batches" ? "Batches" :
                    "Students"
                  }</h3>
                  <div className="flex flex-col gap-2 max-h-96 overflow-y-auto">
                    {viewLevel === "organizations" && orgs.map((org) => (
                      <div key={org.org_id} className="flex justify-between items-center bg-gray-50 rounded-xl px-4 py-3 text-sm cursor-pointer hover:bg-gray-100" onClick={() => handleOrgClick(org.org_id)}>
                        <span className="font-medium text-gray-800">{org.org_name}</span>
                        <span className="text-gray-400 text-xs">{org.org_id}</span>
                      </div>
                    ))}
                    {viewLevel === "labs" && filteredLabs.map((lab) => (
                      <div key={lab.lab_id} className="flex justify-between items-center bg-gray-50 rounded-xl px-4 py-3 text-sm cursor-pointer hover:bg-gray-100" onClick={() => handleLabClick(lab.lab_id)}>
                        <div>
                          <p className="font-medium text-gray-800">{lab.lab_name}</p>
                          <p className="text-gray-400 text-xs">{lab.org_id}</p>
                        </div>
                        <span className="text-gray-400 text-xs">{lab.lab_id}</span>
                      </div>
                    ))}
                    {viewLevel === "schools" && filteredSchools.map((school) => (
                      <div key={school.school_id} className="flex justify-between items-center bg-gray-50 rounded-xl px-4 py-3 text-sm cursor-pointer hover:bg-gray-100" onClick={() => handleSchoolClick(school.school_id)}>
                        <div>
                          <p className="font-medium text-gray-800">{school.school_name}</p>
                          <p className="text-gray-400 text-xs capitalize">{school.medium} · {school.lab_id}</p>
                        </div>
                        <span className="text-gray-400 text-xs">{school.school_id}</span>
                      </div>
                    ))}
                    {viewLevel === "subjects" && filteredSubjects.map((subject) => (
                      <div key={`${subject.subject_id}-${subject.academic_year}`} className="flex justify-between items-center bg-gray-50 rounded-xl px-4 py-3 text-sm cursor-pointer hover:bg-gray-100" onClick={() => handleSubjectClick(subject.subject_id, subject.academic_year)}>
                        <div>
                          <p className="font-medium text-gray-800">{subject.subject_name}</p>
                          <p className="text-gray-400 text-xs">{subject.school_id} · {subject.academic_year}</p>
                        </div>
                        <span className="text-gray-400 text-xs">{subject.subject_id}</span>
                      </div>
                    ))}
                    {viewLevel === "batches" && filteredBatches.map((batch) => (
                      <div key={batch.batch_id} className="flex justify-between items-center bg-gray-50 rounded-xl px-4 py-3 text-sm cursor-pointer hover:bg-gray-100" onClick={() => handleBatchClick(batch.batch_id)}>
                        <div>
                          <p className="font-medium text-gray-800">{batch.batch_name}</p>
                          <p className="text-gray-400 text-xs">{batch.school_id} · {batch.subject_id} · {batch.academic_year}</p>
                        </div>
                        <span className="text-gray-400 text-xs">{batch.batch_id}</span>
                      </div>
                    ))}
                    {viewLevel === "students" && shortcutMode && shortcutLoading && filteredStudents.length === 0 && (
                      <p className="text-gray-400 text-sm py-4 text-center">Loading students…</p>
                    )}
                    {viewLevel === "students" && filteredStudents.map((student) => (
                      <div key={student.student_id} className="flex justify-between items-center bg-gray-50 rounded-xl px-4 py-3 text-sm">
                        <div>
                          <p className="font-medium text-gray-800">{student.student_name}</p>
                          <p className="text-gray-400 text-xs">{student.school_id} · {student.academic_year}</p>
                        </div>
                        <span className="text-gray-400 text-xs">{student.student_id}</span>
                      </div>
                    ))}
                  </div>
                  {viewLevel === "students" && shortcutMode && (
                    <div className="flex items-center justify-between gap-3 pt-4 mt-3 border-t border-gray-100">
                      <p className="text-xs text-gray-400">
                        {shortcutTotal === 0 ? "No students" : `Showing ${(shortcutPage - 1) * STUDENT_PAGE_SIZE + 1}–${Math.min(shortcutPage * STUDENT_PAGE_SIZE, shortcutTotal)} of ${shortcutTotal.toLocaleString()}`}
                      </p>
                      {shortcutPages > 1 && (
                        <div className="flex items-center gap-3">
                          <button
                            onClick={() => loadShortcutStudents(shortcutPage - 1)}
                            disabled={shortcutPage <= 1 || shortcutLoading}
                            className="px-3 py-1.5 text-xs font-semibold rounded-lg border border-gray-200 text-gray-600 hover:bg-gray-50 disabled:opacity-40 disabled:cursor-not-allowed"
                          >Previous</button>
                          <span className="text-xs text-gray-500">Page {shortcutPage} of {shortcutPages}</span>
                          <button
                            onClick={() => loadShortcutStudents(shortcutPage + 1)}
                            disabled={shortcutPage >= shortcutPages || shortcutLoading}
                            className="px-3 py-1.5 text-xs font-semibold rounded-lg border border-gray-200 text-gray-600 hover:bg-gray-50 disabled:opacity-40 disabled:cursor-not-allowed"
                          >Next</button>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              </>
            )}
          </div>
        )}
      </div>

      {/* Entity Edit Modal */}
      {editingEntity && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 backdrop-blur-sm px-4">
          <div className="bg-white rounded-2xl shadow-2xl w-full max-w-md p-6 flex flex-col gap-4">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-xl bg-blue-100 flex items-center justify-center flex-shrink-0">
                <svg width="20" height="20" fill="none" viewBox="0 0 24 24">
                  <path d="M11 4H4a2 2 0 00-2 2v14a2 2 0 002 2h14a2 2 0 002-2v-7" stroke="#2563eb" strokeWidth="2" strokeLinecap="round"/>
                  <path d="M18.5 2.5a2.121 2.121 0 013 3L12 15l-4 1 1-4 9.5-9.5z" stroke="#2563eb" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"/>
                </svg>
              </div>
              <div>
                <h3 className="font-bold text-gray-900 text-base">Edit {editingEntity.type.slice(0, -1).charAt(0).toUpperCase() + editingEntity.type.slice(1, -1)}</h3>
                <p className="text-gray-400 text-xs">{editingEntity.id}</p>
              </div>
            </div>

            <div className="flex flex-col gap-3">
              {editingEntity.type === "organizations" && (
                <div>
                  <label className="block text-xs font-semibold text-gray-600 mb-1">Organization Name</label>
                  <input className={inputClass} value={editingEntity.data.org_name} onChange={(e) => setEditingEntity({ ...editingEntity, data: { ...editingEntity.data, org_name: e.target.value } })} />
                </div>
              )}
              {editingEntity.type === "labs" && (
                <>
                  <div>
                    <label className="block text-xs font-semibold text-gray-600 mb-1">Lab Name</label>
                    <input className={inputClass} value={editingEntity.data.lab_name} onChange={(e) => setEditingEntity({ ...editingEntity, data: { ...editingEntity.data, lab_name: e.target.value } })} />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-gray-600 mb-1">Organization</label>
                    <select className={inputClass} value={editingEntity.data.org_id} onChange={(e) => setEditingEntity({ ...editingEntity, data: { ...editingEntity.data, org_id: e.target.value } })}>
                      <option value="">Select Organization</option>
                      {orgs.map((o) => <option key={o.org_id} value={o.org_id}>{o.org_name}</option>)}
                    </select>
                  </div>
                </>
              )}
              {editingEntity.type === "schools" && (
                <>
                  <div>
                    <label className="block text-xs font-semibold text-gray-600 mb-1">School Name</label>
                    <input className={inputClass} value={editingEntity.data.school_name} onChange={(e) => setEditingEntity({ ...editingEntity, data: { ...editingEntity.data, school_name: e.target.value } })} />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-gray-600 mb-1">Lab</label>
                    <select className={inputClass} value={editingEntity.data.lab_id} onChange={(e) => setEditingEntity({ ...editingEntity, data: { ...editingEntity.data, lab_id: e.target.value } })}>
                      <option value="">Select Lab</option>
                      {labs.map((l) => <option key={l.lab_id} value={l.lab_id}>{l.lab_name}</option>)}
                    </select>
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-gray-600 mb-1">Medium</label>
                    <input className={inputClass} value={editingEntity.data.medium} onChange={(e) => setEditingEntity({ ...editingEntity, data: { ...editingEntity.data, medium: e.target.value } })} />
                  </div>
                </>
              )}
              {editingEntity.type === "subjects" && (
                <div>
                  <label className="block text-xs font-semibold text-gray-600 mb-1">Subject Name</label>
                  <input className={inputClass} value={editingEntity.data.subject_name} onChange={(e) => setEditingEntity({ ...editingEntity, data: { ...editingEntity.data, subject_name: e.target.value } })} />
                </div>
              )}
              {editingEntity.type === "batches" && (
                <div>
                  <label className="block text-xs font-semibold text-gray-600 mb-1">Batch Name</label>
                  <input className={inputClass} value={editingEntity.data.batch_name} onChange={(e) => setEditingEntity({ ...editingEntity, data: { ...editingEntity.data, batch_name: e.target.value } })} />
                </div>
              )}
            </div>

            <div className="flex gap-3">
              <button onClick={() => setEditingEntity(null)} className="flex-1 py-2.5 rounded-xl border border-gray-200 text-gray-600 text-sm font-semibold hover:bg-gray-50 transition">
                Cancel
              </button>
              <button onClick={handleSaveEntityEdit} className="flex-1 py-2.5 rounded-xl bg-blue-600 hover:bg-blue-700 text-white text-sm font-bold transition">
                Save Changes
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Student Edit Modal */}
      {editingStudent && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 backdrop-blur-sm px-4">
          <div className="bg-white rounded-2xl shadow-2xl w-full max-w-md p-6 flex flex-col gap-4">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-xl bg-blue-100 flex items-center justify-center flex-shrink-0">
                <svg width="20" height="20" fill="none" viewBox="0 0 24 24">
                  <path d="M11 4H4a2 2 0 00-2 2v14a2 2 0 002 2h14a2 2 0 002-2v-7" stroke="#2563eb" strokeWidth="2" strokeLinecap="round"/>
                  <path d="M18.5 2.5a2.121 2.121 0 013 3L12 15l-4 1 1-4 9.5-9.5z" stroke="#2563eb" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"/>
                </svg>
              </div>
              <div>
                <h3 className="font-bold text-gray-900 text-base">Edit Student</h3>
                <p className="text-gray-400 text-xs">{editingStudent.student_id}</p>
              </div>
            </div>

            <div className="flex flex-col gap-3">
              <div>
                <label className="block text-xs font-semibold text-gray-600 mb-1">Student Name</label>
                <input className={inputClass} value={editForm.student_name} onChange={(e) => setEditForm({ ...editForm, student_name: e.target.value })} />
              </div>
              <div>
                <label className="block text-xs font-semibold text-gray-600 mb-1">School</label>
                <select className={inputClass} value={editForm.school_id} onChange={(e) => setEditForm({ ...editForm, school_id: e.target.value, academic_year: "", subject_id: "", batch_id: "" })}>
                  <option value="">Select School</option>
                  {schools.map((s) => <option key={s.school_id} value={s.school_id}>{s.school_name}</option>)}
                </select>
              </div>
              <div>
                <label className="block text-xs font-semibold text-gray-600 mb-1">Academic Year</label>
                <select className={inputClass} value={editForm.academic_year} onChange={(e) => setEditForm({ ...editForm, academic_year: e.target.value, subject_id: "", batch_id: "" })}>
                  <option value="">Select Academic Year</option>
                  {[...new Set(subjects.filter(s => s.school_id === editForm.school_id).map(s => s.academic_year))].map((year) => (
                    <option key={year} value={year}>{year}</option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-xs font-semibold text-gray-600 mb-1">Subject</label>
                <select className={inputClass} value={editForm.subject_id} onChange={(e) => setEditForm({ ...editForm, subject_id: e.target.value, batch_id: "" })}>
                  <option value="">Select Subject</option>
                  {subjects.filter(s => s.school_id === editForm.school_id && (!editForm.academic_year || s.academic_year === editForm.academic_year)).map((s) => (
                    <option key={s.subject_id} value={s.subject_id}>{s.subject_name}</option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-xs font-semibold text-gray-600 mb-1">Batch</label>
                <select className={inputClass} value={editForm.batch_id} onChange={(e) => setEditForm({ ...editForm, batch_id: e.target.value })}>
                  <option value="">Select Batch</option>
                  {batches.filter(b => b.school_id === editForm.school_id && (!editForm.subject_id || b.subject_id === editForm.subject_id)).map((b) => (
                    <option key={b.batch_id} value={b.batch_id}>{b.batch_name}</option>
                  ))}
                </select>
              </div>
            </div>

            <div className="flex gap-3">
              <button onClick={() => setEditingStudent(null)} className="flex-1 py-2.5 rounded-xl border border-gray-200 text-gray-600 text-sm font-semibold hover:bg-gray-50 transition">
                Cancel
              </button>
              <button onClick={handleSaveEdit} className="flex-1 py-2.5 rounded-xl bg-blue-600 hover:bg-blue-700 text-white text-sm font-bold transition">
                Save Changes
              </button>
            </div>
          </div>
        </div>
      )}
    </main>
  );
}

export default withAuth(AdminPage, ["superadmin", "admin"]);