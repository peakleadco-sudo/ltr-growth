import { Suspense } from "react";
import { LoginForm } from "./form";

export const metadata = { title: "Sign in · Sports Intelligence" };

export default function LoginPage() {
  return (
    <div className="flex min-h-screen items-center justify-center p-6">
      <div className="card w-full max-w-sm">
        <h1 className="text-lg font-semibold">Sports Intelligence</h1>
        <p className="muted mt-1 text-sm">Quantitative research dashboard. Sign in to continue.</p>
        <Suspense fallback={null}>
          <LoginForm />
        </Suspense>
      </div>
    </div>
  );
}
