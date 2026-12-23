"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import {
  getOrganizations, getLabs, getSchools, getAcademicYears, getSubjects, getBatches,
  getFilteredReports, downloadBatchReports, deleteReport, downloadReportPdf,
  getPendingStudents, generateFromDraft, generateAllDrafts, getGenerateJob
} from "@/lib/api";

import { withAuth } from "@/lib/withAuth";

function ReportsPage() {
  const [orgs, setOrgs] = useState<any[]>([]);
  const [labs, setLabs] = useState<any[]>([]);
  const [schools, setSchools] = useState<any[]>([]);
  const [subjects, setSubjects] = useState<any[]>([]);
  const [batches, setBatches] = useState<any[]>([]);
  const [academicYears, setAcademicYears] = useState<string[]>([]);
  const [reports, setReports] = useState<any[]>([]);
  const [loading, setLoading] = useState(false);
  const [downloading, setDownloading] = useState(false);
  const [showDownloadModal, setShowDownloadModal] = useState(false);
  const [pendingStudents, setPendingStudents] = useState<any[]>([]);
  const [generatingDraft, setGeneratingDraft] = useState<number | null>(null);
  const [generatingAll, setGeneratingAll] = useState(false);
  const [generateProgress, setGenerateProgress] = useState<{ done: number; total: number } | null>(null);

  // Pagination
  const [currentPage, setCurrentPage] = useState(1);
  const [totalPages, setTotalPages] = useState(1);
  const [totalReports, setTotalReports] = useState(0);
  const pageSize = 10;

  // Toast
  const [toast, setToast] = useState("");
  const [toastType, setToastType] = useState<"success" | "error">("success");
  const showToast = (msg: string, type: "success" | "error" = "success") => {
    setToast(msg);
    setToastType(type);
    setTimeout(() => setToast(""), 3000);
  };

  const [filters, setFilters] = useState({
    org_id: "", lab_id: "", school_id: "",
    academic_year: "", subject_id: "", batch_id: "", student_name: ""
  });

  // Cascading loads using teacher API (works for all roles, scoped for teachers)
  useEffect(() => { getOrganizations().then(res => setOrgs(res.data)); }, []);

  useEffect(() => {
    if (filters.org_id) getLabs(filters.org_id).then(res => setLabs(res.data));
    else setLabs([]);
  }, [filters.org_id]);

  useEffect(() => {
    if (filters.lab_id) getSchools(filters.lab_id).then(res => setSchools(res.data));
    else setSchools([]);
  }, [filters.lab_id]);

  useEffect(() => {
    if (filters.school_id) getAcademicYears(filters.school_id).then(res => setAcademicYears(res.data));
    else setAcademicYears([]);
  }, [filters.school_id]);

  useEffect(() => {
    if (filters.school_id && filters.academic_year)
      getSubjects(filters.school_id, filters.academic_year).then(res => setSubjects(res.data));
    else setSubjects([]);
  }, [filters.academic_year]);

  useEffect(() => {
    if (filters.school_id && filters.academic_year && filters.subject_id)
      getBatches(filters.school_id, filters.academic_year, filters.subject_id).then(res => setBatches(res.data));
    else setBatches([]);
  }, [filters.subject_id]);

  const fetchReports = async (f: any, page: number = 1) => {
    setLoading(true);
    try {
      const res = await getFilteredReports({ ...f, page, limit: pageSize });
      setReports(res.data.reports);
      setTotalPages(res.data.pages);
      setTotalReports(res.data.total);
      setCurrentPage(res.data.page);
    } catch {
      showToast("Failed to load reports", "error");
    }
    setLoading(false);
  };

  const updateFilter = (key: string, value: string) => {
    let newFilters = { ...filters, [key]: value };
    if (key === "org_id") newFilters = { ...newFilters, lab_id: "", school_id: "", subject_id: "", batch_id: "" };
    if (key === "lab_id") newFilters = { ...newFilters, school_id: "", subject_id: "", batch_id: "" };
    if (key === "school_id") newFilters = { ...newFilters, subject_id: "", batch_id: "" };
    if (key === "subject_id") newFilters = { ...newFilters, batch_id: "" };
    setFilters(newFilters);

    const batchId = key === "batch_id" ? value : newFilters.batch_id;
    if (batchId) {
      fetchReports(newFilters, 1);
      getPendingStudents(batchId).then(res => setPendingStudents(res.data)).catch(() => setPendingStudents([]));
    } else {
      setReports([]);
      setTotalReports(0);
      setTotalPages(1);
      setPendingStudents([]);
    }
  };

  const handleGenerateFromDraft = async (draftId: number) => {
    setGeneratingDraft(draftId);
    try {
      await generateFromDraft(draftId);
      showToast("Report generated successfully!");
      fetchReports(filters, currentPage);
      if (filters.batch_id) {
        getPendingStudents(filters.batch_id).then(r => setPendingStudents(r.data)).catch(() => setPendingStudents([]));
      }
    } catch (err: any) {
      showToast(err?.response?.data?.detail || "Failed to generate report", "error");
    }
    setGeneratingDraft(null);
  };

  const handleGenerateAllDrafts = async () => {
    if (!filters.batch_id) return;
    const batchId = filters.batch_id;
    setGeneratingAll(true);
    setGenerateProgress(null);
    try {
      // The server generates the PDFs in the background; poll the job until it finishes
      let job = (await generateAllDrafts(batchId)).data;
      while (job.status === "queued" || job.status === "running") {
        setGenerateProgress({ done: job.completed + job.failed, total: job.total });
        await new Promise((r) => setTimeout(r, 1000));
        job = (await getGenerateJob(job.job_id)).data;
      }
      if (job.status === "failed" || job.failed > 0) {
        const first = job.errors?.[0] ? ` First error: ${job.errors[0]}` : "";
        showToast(`Generated ${job.completed} reports, ${job.failed} failed.${first}`, "error");
      } else {
        showToast(`Generated ${job.completed} reports!`);
      }
      fetchReports(filters, 1);
      getPendingStudents(batchId).then(r => setPendingStudents(r.data)).catch(() => setPendingStudents([]));
    } catch (err: any) {
      showToast(err?.response?.data?.detail || "Failed to generate reports", "error");
    }
    setGenerateProgress(null);
    setGeneratingAll(false);
  };

  const handleDeleteReport = async (report: any) => {
    if (!confirm(`Delete report for "${report.student_name}"?\n\nThis cannot be undone.`)) return;
    try {
      await deleteReport(report.id);
      showToast("Report deleted successfully");
      fetchReports(filters, currentPage);
    } catch {
      showToast("Failed to delete report", "error");
    }
  };

  const handleDownloadSingle = async (report: any) => {
    try {
      await downloadReportPdf(report.id, `${report.student_name}_report.pdf`);
    } catch {
      showToast("Failed to download report", "error");
    }
  };

  const handleDownloadBatch = async () => {
    if (!filters.batch_id) return;
    setShowDownloadModal(false);
    setDownloading(true);
    try {
      const res = await downloadBatchReports(filters.batch_id);
      const url = window.URL.createObjectURL(new Blob([res.data]));
      const link = document.createElement("a");
      link.href = url;
      link.download = `${filters.batch_id}_reports.zip`;
      link.click();
      showToast("Batch download started!");
    } catch {
      showToast("Failed to download batch reports", "error");
    }
    setDownloading(false);
  };

  const selectedBatchName = batches.find(b => b.batch_id === filters.batch_id)?.batch_name ?? filters.batch_id;
  const selectedSchoolName = schools.find(s => s.school_id === filters.school_id)?.school_name ?? filters.school_id;

  const selectClass = "w-full border border-gray-200 rounded-xl px-3 py-2.5 sm:px-4 sm:py-3 text-gray-800 bg-white focus:outline-none focus:ring-2 focus:ring-blue-500 transition text-sm disabled:bg-gray-50 disabled:text-gray-400 disabled:cursor-not-allowed";

  return (
    <main className="min-h-screen bg-gray-50">

      {/* Toast */}
      {toast && (
        <div className={`fixed top-4 right-4 z-50 px-4 py-3 rounded-xl text-sm font-medium border shadow-lg transition-all ${toastType === "error" ? "bg-red-50 border-red-200 text-red-700" : "bg-green-50 border-green-200 text-green-700"}`}>
          {toast}
        </div>
      )}

      {/* Header */}
      <div className="bg-white border-b border-gray-200 px-4 sm:px-6 py-4 flex items-center justify-between">
        <div className="flex items-center gap-3">
          <div className="w-8 h-8 rounded-lg bg-blue-600 flex items-center justify-center">
            <svg width="16" height="16" fill="none" viewBox="0 0 24 24">
              <path d="M9 12h6M9 16h6M9 8h6M5 4h14a1 1 0 011 1v14a1 1 0 01-1 1H5a1 1 0 01-1-1V5a1 1 0 011-1z" stroke="white" strokeWidth="2" strokeLinecap="round" />
            </svg>
          </div>
          <span className="font-bold text-gray-900 text-base sm:text-lg">Reports</span>
        </div>
        <div className="flex items-center gap-2 sm:gap-4">
          <Link href="/teacher" className="text-xs sm:text-sm text-gray-500 hover:text-blue-600 transition">Teacher</Link>
          <Link href="/admin" className="text-xs sm:text-sm text-gray-500 hover:text-blue-600 transition">Admin</Link>
        </div>
      </div>

      <div className="max-w-5xl mx-auto px-4 sm:px-6 py-6 sm:py-10">
        <h2 className="text-xl sm:text-2xl font-bold text-gray-900 mb-1">Generated Reports</h2>
        <p className="text-gray-500 mb-6 sm:mb-8 text-sm">Filter by organization, lab, school, subject and batch to find reports.</p>

        {/* Filters */}
        <div className="bg-white rounded-2xl border border-gray-200 shadow-sm p-4 sm:p-6 mb-6">
          <h3 className="font-bold text-gray-800 text-sm mb-4">Filter Reports</h3>
          <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-3">
            <select className={selectClass} value={filters.org_id} onChange={(e) => updateFilter("org_id", e.target.value)}>
              <option value="">All Organizations</option>
              {orgs.map(o => <option key={o.org_id} value={o.org_id}>{o.org_name}</option>)}
            </select>

            <select className={selectClass} value={filters.lab_id} onChange={(e) => updateFilter("lab_id", e.target.value)} disabled={!filters.org_id}>
              <option value="">{filters.org_id ? "All Labs" : "Select an org first"}</option>
              {labs.map(l => <option key={l.lab_id} value={l.lab_id}>{l.lab_name}</option>)}
            </select>

            <select className={selectClass} value={filters.school_id} onChange={(e) => updateFilter("school_id", e.target.value)} disabled={!filters.lab_id}>
              <option value="">{filters.lab_id ? "All Schools" : "Select a lab first"}</option>
              {schools.map(s => <option key={s.school_id} value={s.school_id}>{s.school_name}</option>)}
            </select>

            <select className={selectClass} value={filters.academic_year} onChange={(e) => updateFilter("academic_year", e.target.value)} disabled={!filters.school_id}>
              <option value="">{filters.school_id ? "All Academic Years" : "Select a school first"}</option>
              {academicYears.map(year => (
                <option key={year} value={year}>{year}</option>
              ))}
            </select>

            <select className={selectClass} value={filters.subject_id} onChange={(e) => updateFilter("subject_id", e.target.value)} disabled={!filters.academic_year}>
              <option value="">{filters.academic_year ? "All Subjects" : "Select a year first"}</option>
              {subjects.map(s => <option key={s.subject_id} value={s.subject_id}>{s.subject_name}</option>)}
            </select>

            <select className={selectClass} value={filters.batch_id} onChange={(e) => updateFilter("batch_id", e.target.value)} disabled={!filters.subject_id}>
              <option value="">{filters.subject_id ? "All Batches" : "Select a subject first"}</option>
              {batches.map(b => <option key={b.batch_id} value={b.batch_id}>{b.batch_name}</option>)}
            </select>
          </div>
          <div className="mt-3">
            <input
              className={selectClass}
              placeholder="Search by student name..."
              value={filters.student_name}
              onChange={(e) => updateFilter("student_name", e.target.value)}
            />
          </div>
        </div>

        {/* Results header */}
        <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between mb-4 gap-2">
          <p className="text-sm text-gray-500">
            {!filters.batch_id ? "" : loading ? "Loading..." : `${totalReports} report${totalReports !== 1 ? "s" : ""} found`}
          </p>
          <div className="flex items-center gap-2">
            {filters.batch_id && pendingStudents.filter(s => s.has_draft).length > 0 && (
              <button
                onClick={handleGenerateAllDrafts}
                disabled={generatingAll}
                className={`flex items-center gap-2 text-sm font-bold px-4 py-2 rounded-xl text-white transition ${generatingAll ? "bg-gray-400" : "bg-amber-500 hover:bg-amber-600"}`}
              >
                {generatingAll ? (
                  <>
                    <span className="inline-block w-3.5 h-3.5 border-2 border-white/30 border-t-white rounded-full animate-spin"></span>
                    {generateProgress ? `Generating ${generateProgress.done}/${generateProgress.total}...` : "Generating All..."}
                  </>
                ) : (
                  <>
                    <svg width="14" height="14" fill="none" viewBox="0 0 24 24">
                      <path d="M13 10V3L4 14h7v7l9-11h-7z" stroke="white" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"/>
                    </svg>
                    Generate All Drafts
                  </>
                )}
              </button>
            )}
            {filters.batch_id && reports.some(r => r.status === "generated") && (
              <button
                onClick={() => setShowDownloadModal(true)}
                disabled={downloading}
                className={`flex items-center gap-2 text-sm font-bold px-4 py-2 rounded-xl text-white transition ${downloading ? "bg-gray-400" : "bg-green-600 hover:bg-green-700"}`}
              >
                <svg width="14" height="14" fill="none" viewBox="0 0 24 24">
                  <path d="M12 3v12m0 0l-4-4m4 4l4-4M3 17v2a2 2 0 002 2h14a2 2 0 002-2v-2" stroke="white" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"/>
                </svg>
                {downloading ? "Downloading..." : "Download All as ZIP"}
              </button>
            )}
          </div>
        </div>

        {/* Pending Students */}
        {filters.batch_id && pendingStudents.length > 0 && (
          <div className="bg-amber-50 border border-amber-200 rounded-2xl p-4 sm:p-5 mb-6">
            <div className="flex items-center gap-2 mb-3">
              <svg width="18" height="18" fill="none" viewBox="0 0 24 24">
                <path d="M12 9v4m0 4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" stroke="#d97706" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"/>
              </svg>
              <h3 className="font-bold text-amber-800 text-sm">
                {pendingStudents.length} student{pendingStudents.length !== 1 ? "s" : ""} pending report generation
              </h3>
            </div>
            <div className="flex flex-col gap-2 max-h-60 overflow-y-auto">
              {pendingStudents.map((s) => (
                <div key={s.student_id} className="flex items-center justify-between bg-white rounded-xl px-4 py-3 border border-amber-100">
                  <div className="min-w-0">
                    <p className="font-medium text-gray-800 text-sm truncate">{s.student_name}</p>
                    <p className="text-gray-400 text-xs truncate">{s.student_id}</p>
                  </div>
                  <div className="flex items-center gap-2 flex-shrink-0 ml-3">
                    {s.has_draft ? (
                      <>
                        <span className="text-xs text-amber-600 font-medium bg-amber-100 px-2 py-1 rounded-lg">Draft saved</span>
                        <button
                          onClick={() => handleGenerateFromDraft(s.draft_id)}
                          disabled={generatingDraft === s.draft_id}
                          className={`text-xs font-bold px-3 py-1.5 rounded-lg text-white transition ${generatingDraft === s.draft_id ? "bg-gray-400" : "bg-blue-600 hover:bg-blue-700"}`}
                        >
                          {generatingDraft === s.draft_id ? (
                            <span className="flex items-center gap-1.5">
                              <span className="inline-block w-3 h-3 border-2 border-white/30 border-t-white rounded-full animate-spin"></span>
                              Generating...
                            </span>
                          ) : "Generate"}
                        </button>
                      </>
                    ) : (
                      <span className="text-xs text-gray-400 font-medium bg-gray-100 px-2 py-1 rounded-lg">No data saved</span>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Reports List */}
        {!filters.batch_id ? (
          <div className="text-center text-gray-400 py-20">
            <svg className="mx-auto mb-3 text-gray-300" width="40" height="40" fill="none" viewBox="0 0 24 24">
              <path d="M3 4a1 1 0 011-1h16a1 1 0 011 1v2a1 1 0 01-1 1H4a1 1 0 01-1-1V4zm0 6a1 1 0 011-1h16a1 1 0 011 1v2a1 1 0 01-1 1H4a1 1 0 01-1-1v-2zm0 6a1 1 0 011-1h16a1 1 0 011 1v2a1 1 0 01-1 1H4a1 1 0 01-1-1v-2z" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round"/>
            </svg>
            <p className="text-sm font-medium">Select an organization, lab, school, subject and batch to view reports</p>
          </div>
        ) : loading ? (
          <div className="text-center text-gray-400 py-20">
            <div className="inline-block w-8 h-8 border-4 border-gray-200 border-t-blue-600 rounded-full animate-spin mb-3"></div>
            <p>Loading reports...</p>
          </div>
        ) : reports.length === 0 ? (
          <div className="text-center text-gray-400 py-20">No reports found for this batch.</div>
        ) : (
          <>
            <div className="flex flex-col gap-4">
              {reports.map((report, index) => (
                <div key={report.id ?? index} className={`rounded-2xl border shadow-sm p-4 sm:p-5 ${report.status === "draft" ? "bg-amber-50 border-amber-200" : "bg-white border-gray-200"}`}>
                  <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-3">
                    <div className="flex-1 min-w-0">
                      <div className="flex items-center gap-2">
                        <h3 className="font-bold text-gray-900 text-base sm:text-lg truncate">{report.student_name}</h3>
                        {report.status === "draft" && (
                          <span className="text-xs font-semibold bg-amber-200 text-amber-800 px-2 py-0.5 rounded-lg flex-shrink-0">Draft</span>
                        )}
                      </div>
                      <p className="text-gray-500 text-sm mt-0.5 truncate">
                        {report.subject_name} · {report.school_id} · {report.academic_year}
                      </p>
                      <p className="text-gray-400 text-xs mt-1 capitalize truncate">
                        Medium: {report.medium} · Lab: {report.lab_id} · Batch: {report.batch_id}
                      </p>
                    </div>
                    <div className="flex items-center gap-2 flex-shrink-0">
                      {report.status === "draft" ? (
                        <button
                          onClick={() => handleGenerateFromDraft(report.id)}
                          disabled={generatingDraft === report.id}
                          className={`flex items-center gap-1.5 text-xs sm:text-sm font-semibold px-3 sm:px-4 py-2 rounded-xl text-white transition ${generatingDraft === report.id ? "bg-gray-400" : "bg-blue-600 hover:bg-blue-700"}`}
                        >
                          {generatingDraft === report.id ? (
                            <>
                              <span className="inline-block w-3.5 h-3.5 border-2 border-white/30 border-t-white rounded-full animate-spin"></span>
                              Generating...
                            </>
                          ) : (
                            <>
                              <svg width="14" height="14" fill="none" viewBox="0 0 24 24">
                                <path d="M13 10V3L4 14h7v7l9-11h-7z" stroke="white" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"/>
                              </svg>
                              Generate Report
                            </>
                          )}
                        </button>
                      ) : (
                        <button
                          onClick={() => handleDownloadSingle(report)}
                          className="flex items-center gap-1.5 bg-blue-600 hover:bg-blue-700 text-white text-xs sm:text-sm font-semibold px-3 sm:px-4 py-2 rounded-xl transition"
                        >
                          <svg width="14" height="14" fill="none" viewBox="0 0 24 24">
                            <path d="M12 3v12m0 0l-4-4m4 4l4-4M3 17v2a2 2 0 002 2h14a2 2 0 002-2v-2" stroke="white" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"/>
                          </svg>
                          Download
                        </button>
                      )}
                      <button
                        onClick={() => handleDeleteReport(report)}
                        className="flex items-center gap-1.5 bg-red-500 hover:bg-red-600 text-white text-xs sm:text-sm font-semibold px-3 sm:px-4 py-2 rounded-xl transition"
                      >
                        <svg width="14" height="14" fill="none" viewBox="0 0 24 24">
                          <path d="M6 6l12 12M6 18L18 6" stroke="white" strokeWidth="2" strokeLinecap="round"/>
                        </svg>
                        Delete
                      </button>
                    </div>
                  </div>
                  {report.created_at && (
                    <p className="text-gray-300 text-xs mt-3">
                      {report.status === "draft" ? "Saved" : "Generated"}: {new Date(report.created_at).toLocaleDateString("en-IN", { day: "numeric", month: "long", year: "numeric" })}
                    </p>
                  )}
                </div>
              ))}
            </div>

            {/* Pagination */}
            {totalPages > 1 && (
              <div className="flex items-center justify-center gap-2 mt-6">
                <button
                  onClick={() => fetchReports(filters, currentPage - 1)}
                  disabled={currentPage <= 1}
                  className="px-3 py-2 rounded-lg border border-gray-200 text-sm font-medium disabled:opacity-40 hover:bg-gray-50 transition"
                >
                  Previous
                </button>
                <div className="flex items-center gap-1">
                  {Array.from({ length: totalPages }, (_, i) => i + 1)
                    .filter(p => p === 1 || p === totalPages || Math.abs(p - currentPage) <= 1)
                    .reduce((acc: (number | string)[], p, idx, arr) => {
                      if (idx > 0 && typeof arr[idx - 1] === 'number' && (p as number) - (arr[idx - 1] as number) > 1) acc.push("...");
                      acc.push(p);
                      return acc;
                    }, [])
                    .map((p, i) => typeof p === "string" ? (
                      <span key={`dots-${i}`} className="px-2 text-gray-400 text-sm">...</span>
                    ) : (
                      <button
                        key={p}
                        onClick={() => fetchReports(filters, p as number)}
                        className={`w-9 h-9 rounded-lg text-sm font-medium transition ${currentPage === p ? "bg-blue-600 text-white" : "border border-gray-200 hover:bg-gray-50"}`}
                      >
                        {p}
                      </button>
                    ))}
                </div>
                <button
                  onClick={() => fetchReports(filters, currentPage + 1)}
                  disabled={currentPage >= totalPages}
                  className="px-3 py-2 rounded-lg border border-gray-200 text-sm font-medium disabled:opacity-40 hover:bg-gray-50 transition"
                >
                  Next
                </button>
              </div>
            )}
          </>
        )}
      </div>

      {/* Download Confirmation Modal */}
      {showDownloadModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 backdrop-blur-sm px-4">
          <div className="bg-white rounded-2xl shadow-2xl w-full max-w-sm p-6 flex flex-col gap-5">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-xl bg-green-100 flex items-center justify-center flex-shrink-0">
                <svg width="20" height="20" fill="none" viewBox="0 0 24 24">
                  <path d="M12 3v12m0 0l-4-4m4 4l4-4M3 17v2a2 2 0 002 2h14a2 2 0 002-2v-2" stroke="#16a34a" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"/>
                </svg>
              </div>
              <div>
                <h3 className="font-bold text-gray-900 text-base">Download Reports</h3>
                <p className="text-gray-400 text-xs">This will download a ZIP file</p>
              </div>
            </div>
            <div className="bg-gray-50 rounded-xl p-4 flex flex-col gap-2">
              <div className="flex justify-between text-sm">
                <span className="text-gray-500 font-medium">Batch</span>
                <span className="text-gray-900 font-bold">{selectedBatchName}</span>
              </div>
              {selectedSchoolName && (
                <div className="flex justify-between text-sm">
                  <span className="text-gray-500 font-medium">School</span>
                  <span className="text-gray-900 font-semibold">{selectedSchoolName}</span>
                </div>
              )}
              <div className="flex justify-between text-sm">
                <span className="text-gray-500 font-medium">Format</span>
                <span className="text-gray-900 font-semibold">ZIP (PDF files)</span>
              </div>
            </div>
            <div className="flex gap-3">
              <button
                onClick={() => setShowDownloadModal(false)}
                className="flex-1 py-2.5 rounded-xl border border-gray-200 text-gray-600 text-sm font-semibold hover:bg-gray-50 transition"
              >
                Cancel
              </button>
              <button
                onClick={handleDownloadBatch}
                className="flex-1 py-2.5 rounded-xl bg-green-600 hover:bg-green-700 text-white text-sm font-bold transition"
              >
                Yes, Download
              </button>
            </div>
          </div>
        </div>
      )}

    </main>
  );
}

export default withAuth(ReportsPage, ["superadmin", "admin", "teacher"]);
