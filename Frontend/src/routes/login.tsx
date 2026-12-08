import { createFileRoute, useNavigate } from "@tanstack/react-router";
import { Eye, EyeOff, MoveRight } from "lucide-react";
import { useState } from "react";
import { useAuth } from "@/lib/auth-context";

export const Route = createFileRoute("/login")({
  head: () => ({
    meta: [{ title: "Log in — PrepMate" }],
  }),
  component: LoginPage,
});

const features = [
  "Upload PDF notes & slides",
  "Ask Q&A over notes with citations",
  "Generate topic-wise MCQs",
  "Track recency-weighted mastery",
];

function BrandMark() {
  return (
    <svg className="login-brand-mark" viewBox="0 0 52 42" aria-hidden="true">
      <defs>
        <linearGradient
          id="brand-gradient"
          x1="5"
          x2="47"
          y1="38"
          y2="4"
          gradientUnits="userSpaceOnUse"
        >
          <stop stopColor="#5366e8" />
          <stop offset="1" stopColor="#91a7ff" />
        </linearGradient>
      </defs>
      <path
        d="M2 38 15 8l8 14L37 3l13 4-7 31H31l4-17-13 15-8-12-4 14H2Z"
        fill="url(#brand-gradient)"
      />
      <path d="m17 14 6 10 13-15 8 2-2 7-7-2-13 15-8-11 3-6Z" fill="#d4dcff" fillOpacity=".78" />
    </svg>
  );
}

function LoginPage() {
  const [mode, setMode] = useState<"login" | "signup">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const { login, signup, loading, error } = useAuth();
  const navigate = useNavigate();

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    const ok = mode === "login" ? await login(email, password) : await signup(email, password);
    if (ok) navigate({ to: "/" });
  };

  return (
    <main className="login-page">
      <section className="login-showcase" aria-label="About PrepMate">
        <a className="login-brand" href="/" aria-label="PrepMate home">
          <BrandMark />
          <span>PrepMate</span>
        </a>

        <div className="login-showcase-copy">
          <h1>
            Unlock your personal
            <span>knowledge graph.</span>
          </h1>
          <p className="login-tagline">
            Seamlessly turn your documents into AI-powered study tools,
            <br className="login-desktop-break" /> track your mastery, and prepare effectively.
          </p>
          <ol className="login-feature-list">
            {features.map((feature, index) => (
              <li key={feature}>
                <span className="login-feature-number">{String(index + 1).padStart(2, "0")}</span>
                <span>{feature}</span>
              </li>
            ))}
          </ol>
        </div>

        <p className="login-footnote">PrepMate uses RAG for precision. You own your data.</p>
      </section>

      <section className="login-form-panel" aria-label="Sign in">
        <form className="login-card" onSubmit={handleSubmit}>
          <p className="login-eyebrow">Your workspace</p>
          <h2>{mode === "login" ? "Welcome back" : "Create your account"}</h2>
          <p className="login-card-subtitle">
            {mode === "login"
              ? "Sign in to continue to your personal learning assistant."
              : "Create an account to start learning with PrepMate."}
          </p>

          <div className="login-fields">
            <label htmlFor="login-email">Email</label>
            <input
              id="login-email"
              type="email"
              autoComplete="email"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              required
            />

            <label htmlFor="login-password">Password</label>
            <div className="login-password-wrap">
              <input
                id="login-password"
                type={showPassword ? "text" : "password"}
                autoComplete={mode === "login" ? "current-password" : "new-password"}
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                minLength={8}
                required
              />
              <button
                className="login-show-password"
                type="button"
                onClick={() => setShowPassword((visible) => !visible)}
                aria-label={showPassword ? "Hide password" : "Show password"}
                aria-pressed={showPassword}
              >
                {showPassword ? <EyeOff size={14} /> : <Eye size={14} />}
                <span>{showPassword ? "Hide" : "Show"}</span>
              </button>
            </div>
          </div>

          {error && (
            <p className="login-error" role="alert">
              {error}
            </p>
          )}

          <button className="login-submit" type="submit" disabled={loading}>
            <span>
              {loading ? "Please wait…" : mode === "login" ? "Sign in" : "Create account"}
            </span>
            {!loading && <MoveRight size={16} aria-hidden="true" />}
          </button>

          <p className="login-switch">
            {mode === "login" ? "New to PrepMate?" : "Already have an account?"}{" "}
            <button type="button" onClick={() => setMode(mode === "login" ? "signup" : "login")}>
              {mode === "login" ? "Create account" : "Sign in"}
            </button>
          </p>
          {mode === "login" && (
            <button
              className="login-forgot"
              type="button"
              disabled
              title="Password recovery is not available yet"
            >
              Forgot password?
            </button>
          )}
        </form>
      </section>
    </main>
  );
}
