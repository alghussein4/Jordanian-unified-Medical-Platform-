import { NavLink } from "react-router-dom";
import { Icon } from "./Icons";
import { useAuth } from "../lib/auth";
import { useT } from "../lib/i18n";

const HOSPITAL_ITEMS = [
  { to: "/app/dashboard",     icon: Icon.Dashboard,    tkey: "nav_dashboard" },
  { to: "/app/patients",      icon: Icon.Users,        tkey: "nav_patients" },
  { to: "/app/records",       icon: Icon.Doc,          tkey: "nav_records" },
  { to: "/app/imaging",       icon: Icon.Image,        tkey: "nav_imaging" },
  { to: "/app/intelligence",  icon: Icon.Brain,        tkey: "nav_intelligence" },
  { to: "/app/donors",        icon: Icon.Donor,        tkey: "nav_donors" },
  { to: "/app/living-donors", icon: Icon.Donor,        tkey: "nav_living_donors" },
  { to: "/app/labs",          icon: Icon.Beaker,       tkey: "nav_capacity" },
  { to: "/app/activity",      icon: Icon.Check,        tkey: "nav_activity_log" },
];

const MOH_ITEMS = [
  { to: "/app/coordination",  icon: Icon.Dashboard,    tkey: "nav_dashboard" },
  { to: "/app/coordination",  icon: Icon.Coord,        tkey: "nav_coordination" },
  { to: "/app/surveillance",  icon: Icon.Map,          tkey: "nav_surveillance" },
  { to: "/app/users",         icon: Icon.Users,        tkey: "nav_users" },
  { to: "/app/activity",      icon: Icon.Check,        tkey: "nav_activity_log" },
];

const PATIENT_ITEMS = [
  { to: "/app/patient/dashboard",  icon: Icon.Dashboard, tkey: "nav_my_dashboard" },
  { to: "/app/patient/profile",    icon: Icon.Donor,     tkey: "nav_my_profile" },
  { to: "/app/patient/hospitals",  icon: Icon.Globe,     tkey: "nav_my_hospitals" },
  { to: "/app/patient/relatives",  icon: Icon.Users,     tkey: "nav_my_relatives" },
];

const ALL_ITEMS = [
  { to: "/app/settings",      icon: Icon.Settings,     tkey: "nav_settings" },
];

export function Sidebar() {
  const { user, logout } = useAuth();
  const { t } = useT();

  const isMoh = user?.role === "MOH";
  const HOSPITAL_STAFF_ROLES = ["DOCTOR", "LAB_TECH", "NURSE", "RADIOLOGIST", "HOSPITAL_COORDINATOR", "NEUROLOGIST"];
  const isStaff = HOSPITAL_STAFF_ROLES.includes(user?.role);
  const isPatient = user?.role === "PATIENT";
  const canSeeSettings = ["MOH", "ADMIN"].includes(user?.role);

  return (
    <aside className="hidden md:flex md:flex-col md:w-64 md:shrink-0 border-r border-border bg-surface">
      <div className="px-5 py-6 flex items-center gap-3">
        <Icon.Brand size={36} />
        <div>
          <p className="display text-xl font-bold leading-none">{t("brand")}</p>
          <p className="text-xs text-muted">{t("tagline")}</p>
        </div>
      </div>

      <nav className="px-3 flex-1 overflow-y-auto">
        {isStaff && (
          <Section title={t("nav_hospital")}>
            {HOSPITAL_ITEMS.map(({ to, tkey, icon }) => (
              <SideLink key={tkey} to={to} tkey={tkey} icon={icon} t={t} />
            ))}
          </Section>
        )}
        {isMoh && (
          <Section title={t("nav_ministry")}>
            {MOH_ITEMS.map(({ to, tkey, icon }) => (
              <SideLink key={tkey} to={to} tkey={tkey} icon={icon} t={t} end={tkey === "nav_dashboard"} />
            ))}
          </Section>
        )}
        {isPatient && (
          <Section title={t("nav_patient")}>
            {PATIENT_ITEMS.map(({ to, tkey, icon }) => (
              <SideLink key={to} to={to} tkey={tkey} icon={icon} t={t} />
            ))}
          </Section>
        )}
        {canSeeSettings && (
          <Section title="">
            {ALL_ITEMS.map(({ to, tkey, icon }) => (
              <SideLink key={to} to={to} tkey={tkey} icon={icon} t={t} />
            ))}
          </Section>
        )}
      </nav>

      <div className="border-t border-border p-4">
        <div className="mb-3">
          <p className="text-sm font-medium truncate">{user?.full_name}</p>
          <p className="text-xs text-muted truncate">{user?.email}</p>
        </div>
        <button
          onClick={logout}
          className="w-full inline-flex items-center justify-center gap-2 rounded-xl px-3 py-2 text-sm border border-border hover:bg-elevated"
        >
          <Icon.Logout /> {t("nav_logout")}
        </button>
      </div>
    </aside>
  );
}

function Section({ title, children }) {
  return (
    <div className="mb-2">
      {title ? (
        <p className="px-3 pt-3 pb-1 text-[0.65rem] uppercase tracking-widest text-muted">
          {title}
        </p>
      ) : (
        <div className="my-2 mx-3 border-t border-border" />
      )}
      <ul className="space-y-1">{children}</ul>
    </div>
  );
}

function SideLink({ to, icon: IconCmp, tkey, t, end }) {
  return (
    <li>
      <NavLink
        to={to}
        end={end}
        className={({ isActive }) =>
          `flex items-center gap-3 rounded-xl px-3 py-2 text-sm transition ${
            isActive
              ? "bg-[color-mix(in_oklch,var(--color-primary)_18%,var(--color-surface))] text-[var(--color-primary)]"
              : "text-text hover:bg-elevated"
          }`
        }
      >
        <IconCmp />
        <span>{t(tkey)}</span>
      </NavLink>
    </li>
  );
}
