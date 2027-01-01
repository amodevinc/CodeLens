import { Link, NavLink, useNavigate } from "react-router-dom";
import { LogOut, History, GitPullRequest, Plus } from "lucide-react";
import { useAuth } from "../context/useAuth";

export function Nav() {
  const { user, logout, loading } = useAuth();
  const navigate = useNavigate();

  return (
    <header className="mast">
      <nav className="frame">
        <Link to="/" className="brand">
          <img src="/favicon.svg" alt="" />
          CodeLens
        </Link>
        {!loading && (
          <>
            <div className="links">
              <NavLink to="/" end>
                <GitPullRequest />
                Example review
              </NavLink>
              <a href="/replay.html">Review replay</a>
              {user && (
                <>
                  <NavLink to="/submit">
                    <Plus />
                    New review
                  </NavLink>
                  <NavLink to="/dashboard">
                    <History />
                    History
                  </NavLink>
                </>
              )}
            </div>
            <div className="account">
              {user ? (
                <>
                  <span className="email">{user.email}</span>
                  <button
                    className="icon"
                    title="Sign out"
                    aria-label="Sign out"
                    onClick={() => {
                      logout();
                      navigate("/login");
                    }}
                  >
                    <LogOut />
                  </button>
                </>
              ) : (
                <>
                  <Link className="plain" to="/login">
                    Sign in
                  </Link>
                  <Link className="button primary" to="/register">
                    Create account
                  </Link>
                </>
              )}
            </div>
          </>
        )}
      </nav>
    </header>
  );
}
