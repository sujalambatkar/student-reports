"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import {
  getOrganizations, getLabs, getSchools, getMedium, getAcademicYears,
  getSubjects, getBatches, getStudents, generateReport, saveDraft,
  bulkImport, downloadTemplate, searchStudent, getStudentReports, getRubric, downloadReportPdf
} from "@/lib/api";

import { withAuth } from "@/lib/withAuth";
import { logout } from "@/lib/auth";
import { useRouter } from "next/navigation";

function formatQuestionKey(key: string): string {
  return key.replace(/_/g, " ");
}

function TeacherPage() {
  const router = useRouter();
  const [orgs, setOrgs] = useState<any[]>([]);
  const [labs, setLabs] = useState<any[]>([]);
  const [schools, setSchools] = useState<any[]>([]);
  const [academicYears, setAcademicYears] = useState<any[]>([]);
  const [subjects, setSubjects] = useState<any[]>([]);
  const [batches, setBatches] = useState<any[]>([]);
  const [students, setStudents] = useState<any[]>([]);

  const [globalSearch, setGlobalSearch] = useState("");
  const [globalResults, setGlobalResults] = useState<any[]>([]);
  const [globalSearching, setGlobalSearching] = useState(false);

  const [selectedOrg, setSelectedOrg] = useState("");
  const [selectedLab, setSelectedLab] = useState("");
  const [selectedSchool, setSelectedSchool] = useState("");
  const [medium, setMedium] = useState("");
  const [selectedYear, setSelectedYear] = useState("");
  const [selectedSubject, setSelectedSubject] = useState("");
  const [selectedSubjectName, setSelectedSubjectName] = useState("");
  const [selectedBatch, setSelectedBatch] = useState("");
  const [selectedStudent, setSelectedStudent] = useState("");

  // Rubric-driven state
  const [rubricData, setRubricData] = useState<any>(null);
  const [availablePhases, setAvailablePhases] = useState<string[]>([]);
  const [selectedPhases, setSelectedPhases] = useState<string[]>([]);
  const [hasPhases, setHasPhases] = useState(true); // true = phase picker (IoT), false = all questions shown
  const [questionResponses, setQuestionResponses] = useState<Record<string, Record<string, { response: string; score: number }>>>({});
  const [rubricLoading, setRubricLoading] = useState(false);
  const [rubricError, setRubricError] = useState("");

  const [teacherRemark, setTeacherRemark] = useState("");

  const [submitted, setSubmitted] = useState(false);
  const [saved, setSaved] = useState(false);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [studentReports, setStudentReports] = useState<Record<string, any[]>>({});

  const [importing, setImporting] = useState(false);
  const [importResults, setImportResults] = useState<any>(null);
  const [importSkipped, setImportSkipped] = useState<string[]>([]);
  const [importErrors, setImportErrors] = useState<string[]>([]);

  // Helper: get total question count for a phase
  const getPhaseQuestionCount = (phase: string) => {
    if (!rubricData || !rubricData[phase]) return 0;
    return Object.values(rubricData[phase] as Record<string, any>).reduce(
      (acc: number, questions: any) => acc + Object.keys(questions).length, 0
    );
  };

  // Helper: check if a phase is fully answered
  const isPhaseComplete = (phase: string) => {
    const total = getPhaseQuestionCount(phase);
    const answered = Object.keys(questionResponses[phase] || {}).length;
    return total > 0 && answered === total;
  };

  // Phases that are fully completed
  const completedPhases = selectedPhases.filter(isPhaseComplete);

  // Total/answered across all selected phases (for progress display)
  const totalQuestions = selectedPhases.reduce((acc, phase) => acc + getPhaseQuestionCount(phase), 0);
  const answeredQuestions = selectedPhases.reduce((acc, phase) => {
    return acc + Object.keys(questionResponses[phase] || {}).length;
  }, 0);

  // Enable report if at least one phase is fully answered
  const isReportEnabled =
    selectedOrg && selectedLab && selectedSchool && medium &&
    selectedYear && selectedSubject && selectedBatch && selectedStudent &&
    selectedPhases.length > 0 &&
    completedPhases.length === selectedPhases.length &&
    teacherRemark.trim().length > 0;

  useEffect(() => { getOrganizations().then((res) => setOrgs(res.data)); }, []);

  useEffect(() => {
    if (selectedOrg) {
      setSelectedLab(""); setSelectedSchool(""); setMedium(""); setSelectedYear("");
      setSelectedSubject(""); setSelectedSubjectName(""); setSelectedBatch("");
      setSelectedStudent(""); setSelectedPhases([]); setQuestionResponses({});
      setRubricData(null); setAvailablePhases([]); setHasPhases(true);
      getLabs(selectedOrg).then((res) => setLabs(res.data));
    }
  }, [selectedOrg]);

  useEffect(() => {
    if (selectedLab) {
      setSelectedSchool(""); setMedium(""); setSelectedYear("");
      setSelectedSubject(""); setSelectedSubjectName(""); setSelectedBatch("");
      setSelectedStudent(""); setSelectedPhases([]); setQuestionResponses({});
      setRubricData(null); setAvailablePhases([]); setHasPhases(true);
      getSchools(selectedLab).then((res) => setSchools(res.data));
    }
  }, [selectedLab]);

  useEffect(() => {
    if (selectedSchool) {
      setMedium(""); setSelectedYear(""); setSelectedSubject("");
      setSelectedSubjectName(""); setSelectedBatch("");
      setSelectedStudent(""); setSelectedPhases([]); setQuestionResponses({});
      setRubricData(null); setAvailablePhases([]); setHasPhases(true);
      getMedium(selectedSchool).then((res) => setMedium(res.data.medium));
      getAcademicYears(selectedSchool).then((res) => setAcademicYears(res.data));
    }
  }, [selectedSchool]);

  useEffect(() => {
    if (selectedSchool && selectedYear) {
      setSelectedSubject(""); setSelectedSubjectName("");
      setSelectedBatch(""); setSelectedStudent("");
      setSelectedPhases([]); setQuestionResponses({});
      setRubricData(null); setAvailablePhases([]); setHasPhases(true);
      getSubjects(selectedSchool, selectedYear).then((res) => setSubjects(res.data));
    }
  }, [selectedYear]);

  useEffect(() => {
    if (selectedSubject) {
      setSelectedBatch(""); setSelectedStudent("");
      setSelectedPhases([]); setQuestionResponses({});
      const subjectName = subjects.find((s) => s.subject_id === selectedSubject)?.subject_name ?? "";
      setSelectedSubjectName(subjectName);
      getBatches(selectedSchool, selectedYear, selectedSubject).then((res) => setBatches(res.data));

      // Fetch rubric for this subject
      if (subjectName) {
        setRubricLoading(true);
        setRubricError("");
        getRubric(subjectName)
          .then((res) => {
            setRubricData(res.data.rubric);
            setAvailablePhases(res.data.phases);
            const phased = res.data.has_phases ?? true;
            setHasPhases(phased);
            // For non-phased subjects, auto-select all phases immediately
            if (!phased) {
              setSelectedPhases(res.data.phases);
            }
          })
          .catch((err) => {
            setRubricData(null);
            setAvailablePhases([]);
            setHasPhases(true);
            setRubricError(err?.response?.data?.detail ?? "Failed to load rubric. Please upload a rubric for this subject first.");
          })
          .finally(() => setRubricLoading(false));
      }
    }
  }, [selectedSubject]);

  useEffect(() => {
    if (selectedBatch) {
      setSelectedStudent(""); setQuestionResponses({});
      // For non-phased subjects, keep all phases selected; for phased, reset
      if (hasPhases) {
        setSelectedPhases([]);
      } else {
        setSelectedPhases(availablePhases);
      }
      getStudents(selectedSchool, selectedYear, selectedSubject, selectedBatch).then((res) => setStudents(res.data));
    }
  }, [selectedBatch]);

  const handlePhaseToggle = (phase: string) => {
    setSelectedPhases((prev) => {
      if (prev.includes(phase)) {
        // Remove phase and its responses
        const newPhases = prev.filter((p) => p !== phase);
        setQuestionResponses((prevResponses) => {
          const updated = { ...prevResponses };
          delete updated[phase];
          return updated;
        });
        return newPhases;
      } else {
        return [...prev, phase];
      }
    });
  };

  const handleQuestionResponse = (phase: string, questionKey: string, response: string, score: number) => {
    setQuestionResponses((prev) => ({
      ...prev,
      [phase]: {
        ...(prev[phase] || {}),
        [questionKey]: { response, score },
      },
    }));
  };

  const handleMultiSelectToggle = (phase: string, questionKey: string, option: string) => {
    setQuestionResponses((prev) => {
      const current = prev[phase]?.[questionKey]?.response ?? "";
      const selected = current ? current.split(", ") : [];
      const updated = selected.includes(option)
        ? selected.filter((s) => s !== option)
        : [...selected, option];
      const newResponse = updated.join(", ");
      if (!newResponse) {
        // Remove the key entirely if nothing selected
        const phaseResponses = { ...(prev[phase] || {}) };
        delete phaseResponses[questionKey];
        return { ...prev, [phase]: phaseResponses };
      }
      return {
        ...prev,
        [phase]: { ...(prev[phase] || {}), [questionKey]: { response: newResponse, score: 0 } },
      };
    });
  };

  const handleGenerateReport = async () => {
    setLoading(true);
    try {
      // Only include fully completed phases in the report
      const phaseResults: Record<string, { questions: Record<string, { response: string; score: number }> }> = {};
      for (const phase of completedPhases) {
        phaseResults[phase] = { questions: questionResponses[phase] || {} };
      }

      const data: any = {
        org_id: selectedOrg,
        lab_id: selectedLab,
        school_id: selectedSchool,
        academic_year: selectedYear,
        medium,
        subject_id: selectedSubject,
        subject_name: selectedSubjectName,
        batch_id: selectedBatch,
        batch_name: batches.find((b) => b.batch_id === selectedBatch)?.batch_name ?? "",
        student_id: selectedStudent,
        student_name: students.find((s) => s.student_id === selectedStudent)?.student_name ?? "",
        selected_phases: completedPhases,
        phase_results: phaseResults,
        teacher_remark: teacherRemark.trim(),
      };
      const response = await generateReport(data);
      const pdf_base64 = response.data.pdf_base64;
      const linkSource = `data:application/pdf;base64,${pdf_base64}`;
      const downloadLink = document.createElement("a");
      const studentName = students.find((s) => s.student_id === selectedStudent)?.student_name ?? "student";
      downloadLink.href = linkSource;
      downloadLink.download = `${studentName}_report.pdf`;
      downloadLink.click();
      setSubmitted(true);
      setTimeout(() => setSubmitted(false), 3000);
    } catch (error: any) {
      alert(`Failed to generate report: ${error?.response?.data?.detail ?? "Unknown error"}`);
    } finally {
      setLoading(false);
    }
  };

  const handleSaveDraft = async () => {
    setSaving(true);
    try {
      const phaseResults: Record<string, { questions: Record<string, { response: string; score: number }> }> = {};
      for (const phase of completedPhases) {
        phaseResults[phase] = { questions: questionResponses[phase] || {} };
      }

      const data: any = {
        org_id: selectedOrg,
        lab_id: selectedLab,
        school_id: selectedSchool,
        academic_year: selectedYear,
        medium,
        subject_id: selectedSubject,
        subject_name: selectedSubjectName,
        batch_id: selectedBatch,
        batch_name: batches.find((b) => b.batch_id === selectedBatch)?.batch_name ?? "",
        student_id: selectedStudent,
        student_name: students.find((s) => s.student_id === selectedStudent)?.student_name ?? "",
        selected_phases: completedPhases,
        phase_results: phaseResults,
        teacher_remark: teacherRemark.trim(),
      };
      await saveDraft(data);
      setSaved(true);
      setTimeout(() => setSaved(false), 3000);
    } catch (error: any) {
      alert(`Failed to save draft: ${error?.response?.data?.detail ?? "Unknown error"}`);
    } finally {
      setSaving(false);
    }
  };

  const selectClass = "w-full border border-gray-200 rounded-xl px-4 py-3 text-gray-800 bg-white focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-transparent transition";

  return (
    <main className="min-h-screen bg-gray-50">

      {/* Header */}
      <div className="bg-white border-b border-gray-200 px-4 sm:px-6 py-4 flex items-center justify-between">
        <div className="flex items-center gap-2 sm:gap-3">
          <div className="w-8 h-8 rounded-lg bg-blue-600 flex items-center justify-center flex-shrink-0">
            <svg width="16" height="16" fill="none" viewBox="0 0 24 24">
              <path d="M9 12h6M9 16h6M9 8h6M5 4h14a1 1 0 011 1v14a1 1 0 01-1 1H5a1 1 0 01-1-1V5a1 1 0 011-1z" stroke="white" strokeWidth="2" strokeLinecap="round" />
            </svg>
          </div>
          <span className="font-bold text-gray-900 text-base sm:text-lg">Teacher</span>
        </div>
        <div className="flex items-center gap-2 sm:gap-4">
          <Link href="/reports" className="text-xs sm:text-sm text-blue-600 font-semibold hover:text-blue-700 transition">Reports</Link>
          <button onClick={() => { logout().finally(() => router.push("/login")); }} className="text-xs sm:text-sm text-red-400 hover:text-red-600 font-semibold transition">Logout</button>
        </div>
      </div>

      <div className="max-w-2xl mx-auto px-4 sm:px-6 py-6 sm:py-10">

        {/* Global Student Search */}
          <div className="mb-6 bg-white border border-gray-200 rounded-2xl p-5">
            <h3 className="font-bold text-gray-900 text-sm mb-3">Quick Student Search</h3>
            <input
              className={selectClass}
              placeholder="Search any student by name..."
              value={globalSearch}
              onChange={async (e) => {
                setGlobalSearch(e.target.value);
                if (!e.target.value) { setGlobalResults([]); return; }
                setGlobalSearching(true);
                const res = await searchStudent(e.target.value);
                setGlobalResults(res.data);
                setGlobalSearching(false);
              }}
            />
            {globalSearching && (
              <p className="text-gray-400 text-xs mt-2">Searching...</p>
            )}
            {globalResults.length > 0 && (
              <div className="mt-3 flex flex-col gap-2 max-h-48 overflow-y-auto">
                {globalResults.map((s) => (
                  <div key={s.student_id} className="bg-gray-50 rounded-xl px-4 py-3 text-sm">
                    <div className="flex justify-between items-center">
                      <div>
                        <p className="font-medium text-gray-800">{s.student_name}</p>
                        <p className="text-gray-400 text-xs">{s.school_id} · {s.academic_year} · {s.batch_id}</p>
                      </div>
                      <button
                        onClick={async () => {
                          if (studentReports[s.student_id]) {
                            setStudentReports(prev => { const n = {...prev}; delete n[s.student_id]; return n; });
                            return;
                          }
                          try {
                            const reportRes = await getStudentReports(s.student_id);
                            setStudentReports(prev => ({ ...prev, [s.student_id]: reportRes.data }));
                          } catch (err) {
                            console.error("error fetching reports:", err);
                          }
                        }}
                        className="text-xs text-blue-500 hover:text-blue-700 font-semibold transition"
                      >
                        {studentReports[s.student_id] ? "Hide Reports" : "View Reports"}
                      </button>
                    </div>

                    {studentReports[s.student_id] && (
                      <div className="mt-2 flex flex-col gap-1.5">
                        {studentReports[s.student_id].length === 0 ? (
                          <p className="text-gray-400 text-xs">No reports generated yet</p>
                        ) : (
                          studentReports[s.student_id].map((report, i) => (
                            <div key={i} className="flex justify-between items-center bg-white border border-gray-200 rounded-lg px-3 py-2">
                              <div>
                                <p className="text-xs font-medium text-gray-700">{report.subject_name} · {report.academic_year}</p>
                                <p className="text-xs text-gray-400">
                                  {report.created_at ? new Date(report.created_at).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" }) : ""}
                                </p>
                              </div>
                              <button
                                onClick={() =>
                                  downloadReportPdf(report.id, `${s.student_name}_report.pdf`)
                                    .catch(() => alert("Failed to download report"))
                                }
                                className="text-xs bg-blue-600 hover:bg-blue-700 text-white font-semibold px-3 py-1.5 rounded-lg transition"
                              >
                                Download
                              </button>
                            </div>
                          ))
                        )}
                      </div>
                    )}
                  </div>
                ))}
                </div>
            )}
            {globalSearch && !globalSearching && globalResults.length === 0 && (
              <p className="text-gray-400 text-xs mt-2">No students found</p>
            )}
          </div>

        {/* Bulk Import */}
        <div className="mb-6 bg-white border border-gray-200 rounded-2xl p-5 flex items-center justify-between">
          <div>
            <h3 className="font-bold text-gray-900 text-sm">Bulk Import Students</h3>
            <p className="text-gray-400 text-xs mt-0.5">Upload an Excel file to add students in bulk</p>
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
            className="px-4 py-2 rounded-xl text-sm font-bold border border-gray-200 text-gray-700 hover:bg-gray-50 transition"
          >
            Download Template
          </button>
          <label className={`cursor-pointer px-4 py-2 rounded-xl text-sm font-bold text-white transition ${importing ? "bg-gray-400" : "bg-blue-600 hover:bg-blue-700"}`}>
            {importing ? "Importing..." : "Upload File"}
            <input
              type="file"
              accept=".xlsx"
              className="hidden"
              disabled={importing}
              onChange={async (e) => {
                const file = e.target.files?.[0];
                if (!file) return;
                e.target.value = "";
                setImportResults(null);
                setImportSkipped([]);
                setImportErrors([]);
                setImporting(true);
                const formData = new FormData();
                formData.append("file", file);
                try {
                  const res = await bulkImport(formData);
                  if (res.data.error) {
                    setImportErrors([res.data.error, ...(res.data.errors || [])]);
                  } else {
                    setImportResults(res.data.imported);
                    setImportSkipped(res.data.skipped || []);
                    setImportErrors(res.data.errors || []);
                  }
                } catch {
                  setImportErrors(["Import failed — check your file format!"]);
                }
                setImporting(false);
              }}
            />
          </label>
          </div>
        </div>

        {/* Import Results */}
        {(importResults || importErrors.length > 0 || importSkipped.length > 0) && (
          <div className="mb-6 flex flex-col gap-3">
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
            {importSkipped.length > 0 && (
              <div className="bg-yellow-50 border border-yellow-200 rounded-2xl p-5">
                <h3 className="font-bold text-yellow-800 text-sm mb-2">Warning: {importSkipped.length} Skipped (Already Exist)</h3>
                <div className="flex flex-col gap-1 max-h-32 overflow-y-auto">
                  {importSkipped.map((msg, i) => (
                    <p key={i} className="text-yellow-700 text-xs">{msg}</p>
                  ))}
                </div>
              </div>
            )}
            {importErrors.length > 0 && (
              <div className="bg-red-50 border border-red-200 rounded-2xl p-5">
                <h3 className="font-bold text-red-800 text-sm mb-2">Errors: {importErrors.length}</h3>
                <div className="flex flex-col gap-1 max-h-32 overflow-y-auto">
                  {importErrors.map((msg, i) => (
                    <p key={i} className="text-red-700 text-xs">{msg}</p>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}

        <h2 className="text-2xl font-bold text-gray-900 mb-1">Student Learning Observation</h2>
        <p className="text-gray-500 mb-8 text-sm">Select a student and assess each learning indicator for the selected phases.</p>

        <div className="bg-white rounded-2xl shadow-sm border border-gray-200 p-6 flex flex-col gap-5">

          {/* Organization */}
          <div>
            <label className="block text-sm font-semibold text-gray-700 mb-1.5">Organization</label>
            <select className={selectClass} value={selectedOrg} onChange={(e) => setSelectedOrg(e.target.value)}>
              <option value="">Select Organization</option>
              {orgs.map((org) => <option key={org.org_id} value={org.org_id}>{org.org_name}</option>)}
            </select>
          </div>

          {/* Lab */}
          {selectedOrg && (
            <div>
              <label className="block text-sm font-semibold text-gray-700 mb-1.5">Lab Location</label>
              <select className={selectClass} value={selectedLab} onChange={(e) => setSelectedLab(e.target.value)}>
                <option value="">Select Lab</option>
                {labs.map((lab) => <option key={lab.lab_id} value={lab.lab_id}>{lab.lab_name}</option>)}
              </select>
            </div>
          )}

          {/* School */}
          {selectedLab && (
            <div>
              <label className="block text-sm font-semibold text-gray-700 mb-1.5">School Name</label>
              <select className={selectClass} value={selectedSchool} onChange={(e) => setSelectedSchool(e.target.value)}>
                <option value="">Select School</option>
                {schools.map((s) => <option key={s.school_id} value={s.school_id}>{s.school_name}</option>)}
              </select>
            </div>
          )}

          {/* Medium */}
          {selectedSchool && (
            <div>
              <label className="block text-sm font-semibold text-gray-700 mb-1.5">Medium</label>
              <div className="w-full border border-gray-200 rounded-xl px-4 py-3 bg-blue-50 text-blue-700 font-medium capitalize">
                {medium}
              </div>
            </div>
          )}

          {/* Academic Year */}
          {medium && (
            <div>
              <label className="block text-sm font-semibold text-gray-700 mb-1.5">Academic Year</label>
              <select className={selectClass} value={selectedYear} onChange={(e) => setSelectedYear(e.target.value)}>
                <option value="">Select Academic Year</option>
                {academicYears.map((year) => <option key={year} value={year}>{year}</option>)}
              </select>
            </div>
          )}

          {/* Subject */}
          {selectedYear && (
            <div>
              <label className="block text-sm font-semibold text-gray-700 mb-1.5">Subject being assessed</label>
              <select className={selectClass} value={selectedSubject} onChange={(e) => setSelectedSubject(e.target.value)}>
                <option value="">Select Subject</option>
                {subjects.map((s) => <option key={s.subject_id} value={s.subject_id}>{s.subject_name}</option>)}
              </select>
              {rubricLoading && <p className="text-gray-400 text-xs mt-1">Loading rubric...</p>}
              {rubricError && <p className="text-red-500 text-xs mt-1">{rubricError}</p>}
            </div>
          )}

          {/* Batch */}
          {selectedSubject && (
            <div>
              <label className="block text-sm font-semibold text-gray-700 mb-1.5">Batch</label>
              <select className={selectClass} value={selectedBatch} onChange={(e) => setSelectedBatch(e.target.value)}>
                <option value="">Select Batch</option>
                {batches.map((b) => <option key={b.batch_id} value={b.batch_id}>{b.batch_name}</option>)}
              </select>
            </div>
          )}

          {/* Student */}
          {selectedBatch && (
            <div>
              <label className="block text-sm font-semibold text-gray-700 mb-1.5">Student Name</label>
              <select className={selectClass} value={selectedStudent} onChange={(e) => { setSelectedStudent(e.target.value); setSelectedPhases(hasPhases ? [] : availablePhases); setQuestionResponses({}); setTeacherRemark(""); }}>
                <option value="">Select Student</option>
                {students.map((s) => <option key={s.student_id} value={s.student_id}>{s.student_name}</option>)}
              </select>
            </div>
          )}

          {/* Phase Selection (Multi-select checkboxes) — only for phased subjects like IoT */}
          {selectedStudent && hasPhases && availablePhases.length > 0 && (
            <>
              <hr className="border-gray-100" />
              <div>
                <label className="block text-sm font-semibold text-gray-700 mb-1.5">Which learning phases are you observing today?</label>
                <p className="text-xs text-gray-400 mb-3">Select one or more phases to assess</p>
                <div className="flex flex-col gap-2">
                  {availablePhases.map((phase) => {
                    const isSelected = selectedPhases.includes(phase);
                    return (
                      <label
                        key={phase}
                        className={`flex items-center gap-3 px-4 py-3 rounded-xl border-2 cursor-pointer transition-all text-sm font-medium ${
                          isSelected
                            ? "border-blue-500 bg-blue-50 text-blue-700"
                            : "border-gray-200 bg-white text-gray-600 hover:border-blue-300"
                        }`}
                      >
                        <input
                          type="checkbox"
                          checked={isSelected}
                          onChange={() => handlePhaseToggle(phase)}
                          className="hidden"
                        />
                        <div className={`w-5 h-5 rounded border-2 flex items-center justify-center ${
                          isSelected ? "border-blue-500 bg-blue-500" : "border-gray-300"
                        }`}>
                          {isSelected && (
                            <svg width="12" height="12" fill="none" viewBox="0 0 24 24">
                              <path d="M5 13l4 4L19 7" stroke="white" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />
                            </svg>
                          )}
                        </div>
                        {phase}
                      </label>
                    );
                  })}
                </div>
              </div>
            </>
          )}

          {/* Per-Phase Assessment Sections — shows for phased (after selection) and non-phased (immediately) */}
          {selectedStudent && selectedPhases.length > 0 && rubricData && (
            <>
              <hr className="border-gray-100" />
              <div className="flex items-center justify-between">
                <h3 className="text-lg font-bold text-gray-900">Assessment</h3>
                <span className="text-xs font-semibold text-gray-400">
                  {answeredQuestions} / {totalQuestions} answered
                </span>
              </div>

              {selectedPhases.map((phase) => {
                if (!rubricData[phase]) return null;

                const phaseQuestionCount = getPhaseQuestionCount(phase);
                const phaseAnswered = Object.keys(questionResponses[phase] || {}).length;
                const complete = isPhaseComplete(phase);

                // For non-phased subjects, render dimensions directly without a phase wrapper
                if (!hasPhases) {
                  return (
                    <div key={phase} className="flex flex-col gap-4">
                      {Object.entries(rubricData[phase] as Record<string, any>).map(([dimension, questions]) => (
                        <div key={dimension} className="bg-gray-50 border border-gray-200 rounded-xl p-4">
                          <p className="font-semibold text-gray-700 mb-4 text-sm">{dimension}</p>
                          <div className="flex flex-col gap-4">
                            {Object.entries(questions as Record<string, any>).map(([questionKey, responsesRaw]) => {
                              const responses: { response: string; score: number }[] = Array.isArray(responsesRaw)
                                ? responsesRaw
                                : responsesRaw?.responses ?? [];
                              const isMulti: boolean = !Array.isArray(responsesRaw) && responsesRaw?.multi_select === true;
                              const selected = questionResponses[phase]?.[questionKey];
                              const selectedValues = isMulti ? (selected?.response ? selected.response.split(", ") : []) : [];
                              return (
                                <div key={questionKey} className="bg-white rounded-lg border border-gray-100 p-3">
                                  <div className="flex items-center gap-2 mb-2">
                                    <p className="text-sm font-medium text-gray-800">{formatQuestionKey(questionKey)}</p>
                                    {isMulti && <span className="text-xs text-purple-600 font-semibold bg-purple-50 px-2 py-0.5 rounded-full">Multi-select</span>}
                                  </div>
                                  <div className="flex flex-wrap gap-2">
                                    {responses.map((opt) => {
                                      const isChecked = isMulti ? selectedValues.includes(opt.response) : selected?.response === opt.response;
                                      return (
                                        <label
                                          key={`${phase}-${questionKey}-${opt.response}`}
                                          className={`flex items-center gap-2 px-3 py-1.5 rounded-lg border cursor-pointer transition-all text-xs font-medium ${
                                            isChecked
                                              ? "border-blue-500 bg-blue-50 text-blue-700"
                                              : "border-gray-200 bg-gray-50 text-gray-600 hover:border-blue-300"
                                          }`}
                                        >
                                          <input
                                            type={isMulti ? "checkbox" : "radio"}
                                            name={`${phase}-${questionKey}`}
                                            value={opt.response}
                                            checked={isChecked}
                                            onChange={() => isMulti
                                              ? handleMultiSelectToggle(phase, questionKey, opt.response)
                                              : handleQuestionResponse(phase, questionKey, opt.response, opt.score)
                                            }
                                            className="hidden"
                                          />
                                          {opt.response}
                                        </label>
                                      );
                                    })}
                                  </div>
                                </div>
                              );
                            })}
                          </div>
                        </div>
                      ))}
                    </div>
                  );
                }

                // Phased subjects (IoT) — show phase header with progress
                return (
                  <div key={phase} className={`rounded-2xl overflow-hidden border ${complete ? "border-green-300" : "border-blue-200"}`}>
                    <div className={`px-5 py-3 flex items-center justify-between ${complete ? "bg-green-50" : "bg-blue-50"}`}>
                      <div className="flex items-center gap-2">
                        {complete && (
                          <svg width="16" height="16" fill="none" viewBox="0 0 24 24">
                            <path d="M5 13l4 4L19 7" stroke="#16a34a" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" />
                          </svg>
                        )}
                        <h4 className={`font-bold text-sm ${complete ? "text-green-800" : "text-blue-800"}`}>{phase}</h4>
                      </div>
                      <span className={`text-xs font-semibold ${complete ? "text-green-600" : "text-blue-500"}`}>
                        {complete ? "Complete" : `${phaseAnswered} / ${phaseQuestionCount} answered`}
                      </span>
                    </div>
                    <div className="p-4 flex flex-col gap-4">
                      {Object.entries(rubricData[phase] as Record<string, any>).map(([dimension, questions]) => (
                        <div key={dimension} className="bg-gray-50 border border-gray-200 rounded-xl p-4">
                          <p className="font-semibold text-gray-700 mb-4 text-sm">{dimension}</p>
                          <div className="flex flex-col gap-4">
                            {Object.entries(questions as Record<string, any>).map(([questionKey, responsesRaw]) => {
                              const responses: { response: string; score: number }[] = Array.isArray(responsesRaw)
                                ? responsesRaw
                                : responsesRaw?.responses ?? [];
                              const isMulti: boolean = !Array.isArray(responsesRaw) && responsesRaw?.multi_select === true;
                              const selected = questionResponses[phase]?.[questionKey];
                              const selectedValues = isMulti ? (selected?.response ? selected.response.split(", ") : []) : [];

                              return (
                                <div key={questionKey} className="bg-white rounded-lg border border-gray-100 p-3">
                                  <div className="flex items-center gap-2 mb-2">
                                    <p className="text-sm font-medium text-gray-800">{formatQuestionKey(questionKey)}</p>
                                    {isMulti && <span className="text-xs text-purple-600 font-semibold bg-purple-50 px-2 py-0.5 rounded-full">Multi-select</span>}
                                  </div>
                                  <div className="flex flex-wrap gap-2">
                                    {responses.map((opt) => {
                                      const isChecked = isMulti ? selectedValues.includes(opt.response) : selected?.response === opt.response;
                                      return (
                                        <label
                                          key={`${phase}-${questionKey}-${opt.response}`}
                                          className={`flex items-center gap-2 px-3 py-1.5 rounded-lg border cursor-pointer transition-all text-xs font-medium ${
                                            isChecked
                                              ? "border-blue-500 bg-blue-50 text-blue-700"
                                              : "border-gray-200 bg-gray-50 text-gray-600 hover:border-blue-300"
                                          }`}
                                        >
                                          <input
                                            type={isMulti ? "checkbox" : "radio"}
                                            name={`${phase}-${questionKey}`}
                                            value={opt.response}
                                            checked={isChecked}
                                            onChange={() => isMulti
                                              ? handleMultiSelectToggle(phase, questionKey, opt.response)
                                              : handleQuestionResponse(phase, questionKey, opt.response, opt.score)
                                            }
                                            className="hidden"
                                          />
                                          {opt.response}
                                        </label>
                                      );
                                    })}
                                  </div>
                                </div>
                              );
                            })}
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                );
              })}
            </>
          )}

          {/* Teacher's Remark */}
          {selectedStudent && (
            <>
              <hr className="border-gray-100" />
              <div>
                <label className="block text-sm font-semibold text-gray-700 mb-1.5">Teacher's Remark</label>
                <p className="text-xs text-gray-400 mb-2">Will be printed at the end of the report</p>
                <textarea
                  className="w-full border border-gray-200 rounded-xl px-4 py-3 text-gray-800 bg-white focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-transparent transition text-sm resize-none"
                  rows={3}
                  placeholder="Write your observations or remarks about this student..."
                  value={teacherRemark}
                  onChange={(e) => setTeacherRemark(e.target.value)}
                />
              </div>
            </>
          )}

          {/* Save + Generate Buttons */}
          <div className="mt-2 flex gap-3">
            <button
              onClick={handleSaveDraft}
              disabled={!isReportEnabled || saving || loading}
              className={`flex-1 py-3.5 rounded-xl font-bold text-base transition-all duration-200 ${isReportEnabled && !saving && !loading ? "bg-white border-2 border-blue-600 text-blue-600 hover:bg-blue-50 shadow-sm hover:shadow-md" : "bg-gray-100 border-2 border-gray-200 text-gray-400 cursor-not-allowed"}`}
            >
              {saving ? (
                <span className="flex items-center justify-center gap-2">
                  <span className="inline-block w-4 h-4 border-2 border-blue-300 border-t-blue-600 rounded-full animate-spin"></span>
                  Saving...
                </span>
              ) : saved ? "Saved!" : "Save"}
            </button>
            <button
              onClick={handleGenerateReport}
              disabled={!isReportEnabled || loading || saving}
              className={`flex-1 py-3.5 rounded-xl text-white font-bold text-base transition-all duration-200 ${isReportEnabled && !loading && !saving ? "bg-blue-600 hover:bg-blue-700 shadow-md hover:shadow-lg" : "bg-gray-200 text-gray-400 cursor-not-allowed"}`}
            >
              {loading ? (
                <span className="flex items-center justify-center gap-2">
                  <span className="inline-block w-4 h-4 border-2 border-white/30 border-t-white rounded-full animate-spin"></span>
                  Generating...
                </span>
              ) : submitted ? "Report Generated!" : completedPhases.length > 0 && hasPhases ? `Generate Report (${completedPhases.length} phase${completedPhases.length > 1 ? "s" : ""})` : "Generate Report"}
            </button>
          </div>

        </div>
      </div>

      {/* Loading Overlay */}
      {loading && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/30 backdrop-blur-sm">
          <div className="bg-white rounded-2xl shadow-2xl p-8 flex flex-col items-center gap-4">
            <div className="w-12 h-12 border-4 border-gray-200 border-t-blue-600 rounded-full animate-spin"></div>
            <p className="text-gray-800 font-semibold">Generating Report...</p>
            <p className="text-gray-400 text-sm">This may take a few seconds</p>
          </div>
        </div>
      )}
    </main>
  );
}

export default withAuth(TeacherPage, ["superadmin", "admin", "teacher"]);
