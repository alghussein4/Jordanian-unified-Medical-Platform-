import { Outlet, Navigate, useLocation } from "react-router-dom";
import { Sidebar } from "../components/Sidebar";
import { Topbar } from "../components/Topbar";
import { useAuth } from "../lib/auth";

// Routes that only the Ministry of Health may visit. Everything else under
// /app is open to any authenticated user (DOCTOR, LAB_TECH, MOH).
const MOH_ONLY = new Set(["/app/coordination", "/app/surveillance", "/app/users"]);

// Routes restricted to clinical staff and MoH coordinators. Patient accounts
// are blocked here as a defence-in-depth layer: the backend also enforces
// this, but blocking it in the router prevents the UI from even attempting
// the API call with a patient token.
const CLINICAL_STAFF_ROLES = new Set([
  "DOCTOR", "LAB_TECH", "NURSE", "RADIOLOGIST", "NEUROLOGIST",
  "HOSPITAL_COORDINATOR", "MOH",
]);

// Routes that hospital staff own. MoH coordinators can still read them
// (they need oversight), so this set is empty by default — kept here as a
// hook in case the brief tightens later.
const HOSPITAL_ONLY = new Set();

export function AppLayout() {
  const { user } = useAuth();
  const { pathname } = useLocation();

  if (!user) return <Navigate to="/login" replace />;

  if (MOH_ONLY.has(pathname) && user.role !== "MOH") {
    return <Navigate to="/app/dashboard" replace />;
  }
  if (HOSPITAL_ONLY.has(pathname) && !["DOCTOR", "LAB_TECH"].includes(user.role)) {
    return <Navigate to="/app/coordination" replace />;
  }
  // Donor card pages are clinical-only. Patient accounts are blocked here so
  // the UI never attempts the fetch — the backend enforces the same rule.
  if (pathname.startsWith("/app/card/") && !CLINICAL_STAFF_ROLES.has(user.role)) {
    return <Navigate to="/app/dashboard" replace />;
  }

  return (
    <div className="min-h-screen flex bg-bg text-text">
      <Sidebar />
      <div className="flex-1 flex flex-col min-w-0">
        <Topbar />
        <main className="flex-1 p-5 md:p-8">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
