"use client";

import { useActionState } from "react";
import { useSearchParams } from "next/navigation";
import { login } from "./actions";

export function LoginForm() {
  const [state, action, pending] = useActionState(login, {});
  const next = useSearchParams().get("next") ?? "/";
  return (
    <form action={action} className="mt-5 space-y-3">
      <input type="hidden" name="next" value={next} />
      <label className="block text-sm">
        Password
        <input name="password" type="password" required autoFocus className="input mt-1 w-full" />
      </label>
      {state?.error && <p className="text-sm text-red-400">{state.error}</p>}
      <button className="btn w-full" disabled={pending}>
        {pending ? "Signing in…" : "Sign in"}
      </button>
    </form>
  );
}
