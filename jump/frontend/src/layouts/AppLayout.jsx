import { Outlet, Navigate, useLocation } from "react-router-dom";
import { Sidebar } from "../components/Sidebar";
import { Topbar } from "../components/Topbar";
import { useAuth } from "../lib/auth";

// Routes that only the Ministry of Health may visit. Everything else under
// /app is open to any authenticated user (DOCTOR, LAB_TECH, MOH).
const MOH_ONLY = new Set(["/app/coordination", "/app/surveillance", "/app/users"]);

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
