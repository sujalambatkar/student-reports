"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { getUsers, createUser, deleteUser, resetPassword, getAllOrgs, getAllLabs } from "@/lib/api";
import { getRole, getEmail, logout } from "@/lib/auth";
import { withAuth } from "@/lib/withAuth";
import { useRouter } from "next/navigation";



function UsersPage() {
  const router = useRouter();
  const currentRole = getRole();
  const currentEmail = getEmail();

  const [users, setUsers] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [form, setForm] = useState({ email: "", password: "", role: "teacher", org_id: "", lab_id: "" });
  const [msg, setMsg] = useState("");
  const [msgType, setMsgType] = useState<"success" | "error">("success");
  const [resetModal, setResetModal] = useState(false);
  const [resetEmail, setResetEmail] = useState("");
  const [resetPwd, setResetPwd] = useState("");
  const [resetting, setResetting] = useState(false);
  const [orgs, setOrgs] = useState<any[]>([]);
  const [labs, setLabs] = useState<any[]>([]);

  const showMsg = (text: string, type: "success" | "error" = "success") => {
    setMsg(text);
    setMsgType(type);
    setTimeout(() => setMsg(""), 3000);
  };

  const fetchUsers = async () => {
    setLoading(true);
    const res = await getUsers();
    setUsers(res.data);
    setLoading(false);
  };

  useEffect(() => { fetchUsers(); getAllOrgs().then(r => setOrgs(r.data)); }, []);

  useEffect(() => {
    if (form.org_id) {
      getAllLabs().then(r => setLabs(r.data.filter((l: any) => l.org_id === form.org_id)));
    } else {
      setLabs([]);
      setForm(f => ({ ...f, lab_id: "" }));
    }
  }, [form.org_id]);

  const handleCreate = async () => {
    if (!form.email || !form.password) {
      showMsg("Please fill in all fields", "error");
      return;
    }
    if (form.password.length < 12) {
      showMsg("Password must be at least 12 characters long", "error");
      return;
    }
    try {
      await createUser(form);
      showMsg(`${form.role === "admin" ? "Admin" : "Teacher"} created successfully!`);
      setForm({ email: "", password: "", role: "teacher", org_id: "", lab_id: "" });
      fetchUsers();
    } catch (err: any) {
      showMsg(err?.response?.data?.detail ?? "Failed to create user", "error");
    }
  };

  const handleDelete = async (email: string) => {
    if (!confirm(`Delete ${email}?`)) return;
    try {
      await deleteUser(email);
      showMsg("User deleted successfully!");
      fetchUsers();
    } catch (err: any) {
      showMsg(err?.response?.data?.detail ?? "Failed to delete user", "error");
    }
  };

  const handleLogout = () => {
    logout().finally(() => router.push("/login"));
  };

  const roleBadge: Record<string, string> = {
    superadmin: "bg-purple-100 text-purple-700",
    admin: "bg-blue-100 text-blue-700",
    teacher: "bg-green-100 text-green-700",
  };

  const inputClass = "w-full border border-gray-200 rounded-xl px-4 py-3 text-gray-800 bg-white focus:outline-none focus:ring-2 focus:ring-blue-500 transition text-sm";

  const handleReset = async () => {
    if (!resetPwd) {
        showMsg("Please enter a new password", "error");
        return;
    }
    if (resetPwd.length < 12) {
        showMsg("Password must be at least 12 characters long", "error");
        return;
    }
    setResetting(true);
    try {
        await resetPassword({ email: resetEmail, new_password: resetPwd });
        showMsg("Password reset successfully!");
        setResetModal(false);
        setResetPwd("");
        setResetEmail("");
    } catch (err: any) {
        showMsg(err?.response?.data?.detail ?? "Failed to reset password", "error");
    }
    setResetting(false);
    };

  return (
    <main className="min-h-screen bg-gray-50">

      {/* Header */}
      <div className="bg-white border-b border-gray-200 px-4 sm:px-6 py-4 flex items-center justify-between">
        <div className="flex items-center gap-2 sm:gap-3">
          <div className="w-8 h-8 rounded-lg bg-purple-600 flex items-center justify-center flex-shrink-0">
            <svg width="16" height="16" fill="none" viewBox="0 0 24 24">
              <path d="M17 21v-2a4 4 0 00-4-4H5a4 4 0 00-4 4v2M23 21v-2a4 4 0 00-3-3.87M16 3.13a4 4 0 010 7.75M13 7a4 4 0 11-8 0 4 4 0 018 0z" stroke="white" strokeWidth="2" strokeLinecap="round"/>
            </svg>
          </div>
          <span className="font-bold text-gray-900 text-base sm:text-lg">Users</span>
        </div>
        <div className="flex items-center gap-2 sm:gap-4">
          <span className="text-xs text-gray-400 hidden sm:inline">{currentEmail}</span>
          <Link href="/admin" className="text-xs sm:text-sm text-gray-500 hover:text-blue-600 transition">Admin</Link>
          <button onClick={handleLogout} className="text-xs sm:text-sm text-red-400 hover:text-red-600 font-semibold transition">Logout</button>
        </div>
      </div>

      <div className="max-w-3xl mx-auto px-4 sm:px-6 py-6 sm:py-10">
        <h2 className="text-xl sm:text-2xl font-bold text-gray-900 mb-1">Manage Users</h2>
        <p className="text-gray-500 mb-8 text-sm">
          {currentRole === "superadmin" ? "Create and manage admins and teachers." : "Create and manage teachers."}
        </p>

        {msg && (
          <div className={`mb-6 px-4 py-3 rounded-xl text-sm font-medium border ${msgType === "error" ? "bg-red-50 border-red-200 text-red-700" : "bg-green-50 border-green-200 text-green-700"}`}>
            {msg}
          </div>
        )}

        <div className="grid grid-cols-1 md:grid-cols-2 gap-6">

          {/* Create User Form */}
          <div className="bg-white rounded-2xl shadow-sm border border-gray-200 p-6">
            <h3 className="font-bold text-gray-900 mb-4 text-base">Create New User</h3>
            <div className="flex flex-col gap-3">
              <input
                className={inputClass}
                placeholder="Email address"
                type="email"
                value={form.email}
                onChange={(e) => setForm({ ...form, email: e.target.value })}
              />
              <input
                className={inputClass}
                placeholder="Password"
                type="password"
                value={form.password}
                onChange={(e) => setForm({ ...form, password: e.target.value })}
              />
              <select
                className={inputClass}
                value={form.role}
                onChange={(e) => setForm({ ...form, role: e.target.value, org_id: "", lab_id: "" })}
              >
                {currentRole === "superadmin" && (
                  <option value="admin">Admin</option>
                )}
                <option value="teacher">Teacher</option>
              </select>
              {form.role === "teacher" && (
                <>
                  <select
                    className={inputClass}
                    value={form.org_id}
                    onChange={(e) => setForm({ ...form, org_id: e.target.value, lab_id: "" })}
                  >
                    <option value="">Assign Organization (optional)</option>
                    {orgs.map((o: any) => (
                      <option key={o.org_id} value={o.org_id}>{o.org_name}</option>
                    ))}
                  </select>
                  {form.org_id && (
                    <select
                      className={inputClass}
                      value={form.lab_id}
                      onChange={(e) => setForm({ ...form, lab_id: e.target.value })}
                    >
                      <option value="">Assign Lab (optional)</option>
                      {labs.map((l: any) => (
                        <option key={l.lab_id} value={l.lab_id}>{l.lab_name}</option>
                      ))}
                    </select>
                  )}
                </>
              )}
              <button
                onClick={handleCreate}
                className="bg-blue-600 hover:bg-blue-700 text-white font-bold py-3 rounded-xl transition text-sm"
              >
                + Create User
              </button>
            </div>
          </div>

          {/* Users List */}
          <div className="bg-white rounded-2xl shadow-sm border border-gray-200 p-6">
            <h3 className="font-bold text-gray-900 mb-4 text-base">Existing Users</h3>
            {loading ? (
              <p className="text-gray-400 text-sm">Loading...</p>
            ) : users.length === 0 ? (
              <p className="text-gray-400 text-sm">No users yet.</p>
            ) : (
              <div className="flex flex-col gap-2 max-h-96 overflow-y-auto">
                {users.map((user) => (
                        <div key={user.email} className="flex flex-col bg-gray-50 rounded-xl px-4 py-3 text-sm gap-2">
                            <div className="flex items-center justify-between gap-2">
                            <p className="font-medium text-gray-800 truncate flex-1">{user.email}</p>
                            <span className={`text-xs font-semibold px-2 py-0.5 rounded-full capitalize flex-shrink-0 ${roleBadge[user.role] ?? "bg-gray-100 text-gray-600"}`}>
                                {user.role}
                            </span>
                            </div>
                            {user.role === "teacher" && (user.assigned_org_id || user.assigned_lab_id) && (
                              <p className="text-xs text-gray-500">
                                {user.assigned_org_id && <span>Org: <span className="font-medium text-gray-700">{user.assigned_org_id}</span></span>}
                                {user.assigned_org_id && user.assigned_lab_id && <span> / </span>}
                                {user.assigned_lab_id && <span>Lab: <span className="font-medium text-gray-700">{user.assigned_lab_id}</span></span>}
                              </p>
                            )}
                            {user.role !== "superadmin" && user.email !== currentEmail && (
                            <div className="flex items-center gap-2">
                                <button
                                onClick={() => { setResetEmail(user.email); setResetModal(true); }}
                                className="flex-1 py-1.5 rounded-lg border border-blue-200 text-blue-500 hover:bg-blue-50 text-xs font-semibold transition"
                                >
                                Reset Password
                                </button>
                                <button
                                onClick={() => handleDelete(user.email)}
                                className="flex-1 py-1.5 rounded-lg border border-red-200 text-red-400 hover:bg-red-50 text-xs font-semibold transition"
                                >
                                Delete
                                </button>
                            </div>
                            )}
                        </div>
                    ))}
              </div>
            )}
          </div>

        </div>
      </div>
      {/* Reset Password Modal */}
        {resetModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 backdrop-blur-sm px-4">
            <div className="bg-white rounded-2xl shadow-2xl w-full max-w-sm p-6 flex flex-col gap-5">

            <div className="flex items-center gap-3">
                <div className="w-10 h-10 rounded-xl bg-blue-100 flex items-center justify-center flex-shrink-0">
                <svg width="20" height="20" fill="none" viewBox="0 0 24 24">
                    <path d="M12 15v2m-6 4h12a2 2 0 002-2v-6a2 2 0 00-2-2H6a2 2 0 00-2 2v6a2 2 0 002 2zm10-10V7a4 4 0 00-8 0v4h8z" stroke="#2563eb" strokeWidth="2" strokeLinecap="round"/>
                </svg>
                </div>
                <div>
                <h3 className="font-bold text-gray-900 text-base">Reset Password</h3>
                <p className="text-gray-400 text-xs">{resetEmail}</p>
                </div>
            </div>

            <div>
                <label className="block text-sm font-semibold text-gray-700 mb-1.5">New Password</label>
                <input
                type="password"
                className="w-full border border-gray-200 rounded-xl px-4 py-3 text-gray-800 bg-white focus:outline-none focus:ring-2 focus:ring-blue-500 transition text-sm"
                placeholder="Enter new password"
                value={resetPwd}
                onChange={(e) => setResetPwd(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && handleReset()}
                />
            </div>

            <div className="flex gap-3">
                <button
                onClick={() => { setResetModal(false); setResetPwd(""); setResetEmail(""); }}
                className="flex-1 py-2.5 rounded-xl border border-gray-200 text-gray-600 text-sm font-semibold hover:bg-gray-50 transition"
                >
                Cancel
                </button>
                <button
                onClick={handleReset}
                disabled={resetting}
                className={`flex-1 py-2.5 rounded-xl text-white text-sm font-bold transition ${resetting ? "bg-gray-400" : "bg-blue-600 hover:bg-blue-700"}`}
                >
                {resetting ? "Resetting..." : "Reset Password"}
                </button>
            </div>

            </div>
        </div>
        )}
    </main>
  );
}

export default withAuth(UsersPage, ["superadmin", "admin"]);