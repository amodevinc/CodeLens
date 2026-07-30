import { Link, useNavigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext";

export function Nav() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();

  return (
    <nav className="border-b border-slate-200 bg-white">
      <div className="mx-auto flex max-w-5xl items-center justify-between px-6 py-4">
        <Link to="/" className="text-lg font-semibold text-slate-900">
          CodeLens
        </Link>
        {user && (
          <div className="flex items-center gap-4 text-sm">
            <Link to="/submit" className="text-slate-600 hover:text-slate-900">
              New Review
            </Link>
            <Link to="/dashboard" className="text-slate-600 hover:text-slate-900">
              Dashboard
            </Link>
            <span className="text-slate-400">{user.email}</span>
            <button
              onClick={() => {
                logout();
                navigate("/login");
              }}
              className="rounded-md border border-slate-300 px-3 py-1.5 text-slate-700 hover:bg-slate-100"
            >
              Log out
            </button>
          </div>
        )}
      </div>
    </nav>
  );
}
