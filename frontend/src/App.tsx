import { NavLink, Navigate, Route, Routes } from "react-router-dom";
import { useAuth } from "./auth";
import Login from "./pages/Login";
import Dashboard from "./pages/Dashboard";
import Subscriptions from "./pages/Subscriptions";
import SavingsPlan from "./pages/SavingsPlan";
import Business from "./pages/Business";
import Household from "./pages/Household";
import Settings from "./pages/Settings";
import Admin from "./pages/Admin";

const links = [
  ["/", "Dashboard"], ["/subscriptions", "Subscriptions"], ["/savings", "Savings plan"],
  ["/household", "Household"], ["/business", "Business"], ["/settings", "Settings"],
];

export default function App() {
  const { user, ready, signOut } = useAuth();
  if (!ready) return <p className="center muted">Loading…</p>;
  if (!user) return <Login />;
  return (
    <div className="shell">
      <aside>
        <h1>SubTrack</h1>
        <nav>
          {links.map(([to, label]) => (
            <NavLink key={to} to={to} end={to === "/"}>{label}</NavLink>
          ))}
          {user.role === "admin" && <NavLink to="/admin">Admin</NavLink>}
        </nav>
        <div className="grow" />
        <p className="muted small">Signed in as <b>{user.username}</b></p>
        <button className="ghost" onClick={signOut}>Sign out</button>
      </aside>
      <main>
        <Routes>
          <Route path="/" element={<Dashboard />} />
          <Route path="/subscriptions" element={<Subscriptions />} />
          <Route path="/savings" element={<SavingsPlan />} />
          <Route path="/household" element={<Household />} />
          <Route path="/business" element={<Business />} />
          <Route path="/settings" element={<Settings />} />
          <Route path="/admin" element={user.role === "admin" ? <Admin /> : <Navigate to="/" />} />
          <Route path="*" element={<Navigate to="/" />} />
        </Routes>
      </main>
    </div>
  );
}
