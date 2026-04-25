import { Routes, Route, Navigate } from "react-router-dom";
import { useAuth } from "./lib/auth";

import { PublicLayout } from "./layouts/PublicLayout";
import { AppLayout } from "./layouts/AppLayout";
import { AuthLayout } from "./layouts/AuthLayout";

import Portal from "./pages/public/Portal.jsx";
import Register from "./pages/public/Register.jsx";
import Card from "./pages/public/Card.jsx";
import Faq from "./pages/public/Faq.jsx";

import Login from "./pages/auth/Login.jsx";

import Dashboard from "./pages/hospital/Dashboard.jsx";
import Patients from "./pages/hospital/Patients.jsx";
import NewPatient from "./pages/hospital/NewPatient.jsx";
import Records from "./pages/hospital/Records.jsx";
import OcrImaging from "./pages/hospital/OcrImaging.jsx";
import Intelligence from "./pages/hospital/Intelligence.jsx";
import Donors from "./pages/hospital/Donors.jsx";
import NewDonor from "./pages/hospital/NewDonor.jsx";
import Labs from "./pages/hospital/Labs.jsx";

import Coordination from "./pages/moh/Coordination.jsx";
import Surveillance from "./pages/moh/Surveillance.jsx";
import Users from "./pages/moh/Users.jsx";

import Settings from "./pages/shared/Settings.jsx";

function RootRedirect() {
  const { user } = useAuth();
  if (!user) return <Portal />;
  if (user.role === "MOH") return <Navigate to="/app/coordination" replace />;
  return <Navigate to="/app/dashboard" replace />;
}

export default function App() {
  return (
    <Routes>
      <Route element={<PublicLayout />}>
        <Route path="/" element={<RootRedirect />} />
        <Route path="/portal" element={<Portal />} />
        <Route path="/register" element={<Register />} />
        <Route path="/card/:token" element={<Card />} />
        <Route path="/faq" element={<Faq />} />
      </Route>

      <Route element={<AuthLayout />}>
        <Route path="/login" element={<Login />} />
      </Route>

      <Route path="/app" element={<AppLayout />}>
        <Route index element={<Navigate to="dashboard" replace />} />
        <Route path="dashboard" element={<Dashboard />} />
        <Route path="patients" element={<Patients />} />
        <Route path="patients/new" element={<NewPatient />} />
        <Route path="records" element={<Records />} />
        <Route path="imaging" element={<OcrImaging />} />
        <Route path="intelligence" element={<Intelligence />} />
        <Route path="donors" element={<Donors />} />
        <Route path="donors/new" element={<NewDonor />} />
        <Route path="labs" element={<Labs />} />
        <Route path="coordination" element={<Coordination />} />
        <Route path="surveillance" element={<Surveillance />} />
        <Route path="users" element={<Users />} />
        <Route path="settings" element={<Settings />} />
      </Route>

      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
