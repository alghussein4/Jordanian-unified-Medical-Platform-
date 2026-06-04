import { Routes, Route, Navigate } from "react-router-dom";
import { useAuth } from "./lib/auth";

import { PublicLayout } from "./layouts/PublicLayout";
import { AppLayout } from "./layouts/AppLayout";

import Landing from "./pages/public/Landing.jsx";
import Register from "./pages/public/Register.jsx";
import Signup from "./pages/public/Signup.jsx";
import Card from "./pages/public/Card.jsx";
import Faq from "./pages/public/Faq.jsx";
import Awareness from "./pages/public/Awareness.jsx";
import ActivateAccount from "./pages/public/ActivateAccount.jsx";

import Dashboard from "./pages/hospital/Dashboard.jsx";
import Patients from "./pages/hospital/Patients.jsx";
import PatientDetail from "./pages/hospital/PatientDetail.jsx";
import NewPatient from "./pages/hospital/NewPatient.jsx";
import Records from "./pages/hospital/Records.jsx";
import OcrImaging from "./pages/hospital/OcrImaging.jsx";
import Ultrasound from "./pages/hospital/Ultrasound.jsx";
import Intelligence from "./pages/hospital/Intelligence.jsx";
import Donors from "./pages/hospital/Donors.jsx";
import NewDonor from "./pages/hospital/NewDonor.jsx";
import Labs from "./pages/hospital/Labs.jsx";
import BrainDeath from "./pages/hospital/BrainDeath.jsx";
import ActivityLog from "./pages/hospital/ActivityLog.jsx";

import Coordination from "./pages/moh/Coordination.jsx";
import Surveillance from "./pages/moh/Surveillance.jsx";
import Users from "./pages/moh/Users.jsx";

import PatientDashboard from "./pages/patient/Dashboard.jsx";
import PatientProfile from "./pages/patient/Profile.jsx";
import PatientHospitals from "./pages/patient/Hospitals.jsx";
import PatientRelatives from "./pages/patient/Relatives.jsx";

import Settings from "./pages/shared/Settings.jsx";

function RootRedirect() {
  const { user } = useAuth();
  if (!user) return <Landing />;
  if (user.role === "MOH") return <Navigate to="/app/coordination" replace />;
  if (user.role === "PATIENT") return <Navigate to="/app/patient/dashboard" replace />;
  return <Navigate to="/app/dashboard" replace />;
}

export default function App() {
  return (
    <Routes>
      {/* Landing & sign-in live outside any layout — the page is self-contained. */}
      <Route path="/" element={<RootRedirect />} />
      <Route path="/login" element={<Landing />} />
      <Route path="/portal" element={<Navigate to="/" replace />} />

      <Route element={<PublicLayout />}>
        <Route path="/signup" element={<Signup />} />
        <Route path="/register" element={<Register />} />
        <Route path="/faq" element={<Faq />} />
        <Route path="/awareness" element={<Awareness />} />
        <Route path="/activate/:uidb64/:token" element={<ActivateAccount />} />
      </Route>

      <Route path="/app" element={<AppLayout />}>
        <Route index element={<Navigate to="dashboard" replace />} />
        <Route path="dashboard" element={<Dashboard />} />
        <Route path="patients" element={<Patients />} />
        <Route path="patients/new" element={<NewPatient />} />
        <Route path="patients/:id" element={<PatientDetail />} />
        <Route path="records" element={<Records />} />
        <Route path="imaging" element={<OcrImaging />} />
        <Route path="ultrasound" element={<Ultrasound />} />
        <Route path="intelligence" element={<Intelligence />} />
        <Route path="donors" element={<Donors />} />
        <Route path="donors/new" element={<NewDonor />} />
        <Route path="living-donors" element={<Navigate to="/app/donors" replace />} />
        <Route path="brain-death/:patientId" element={<BrainDeath />} />
        <Route path="labs" element={<Labs />} />
        <Route path="coordination" element={<Coordination />} />
        <Route path="surveillance" element={<Surveillance />} />
        <Route path="users" element={<Users />} />
        <Route path="card/:token" element={<Card />} />
        <Route path="patient/dashboard"  element={<PatientDashboard />} />
        <Route path="patient/profile"    element={<PatientProfile />} />
        <Route path="patient/hospitals"  element={<PatientHospitals />} />
        <Route path="patient/relatives"  element={<PatientRelatives />} />
        <Route path="activity" element={<ActivityLog />} />
        <Route path="settings" element={<Settings />} />
      </Route>

      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
