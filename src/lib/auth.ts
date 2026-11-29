import "server-only";
import { cookies } from "next/headers";
import { SESSION_COOKIE, verifySessionToken } from "./session";

/** Every Server Function must call this: Server Functions are reachable by direct POST. */
export async function requireSession(): Promise<void> {
  const jar = await cookies();
  if (!(await verifySessionToken(jar.get(SESSION_COOKIE)?.value))) {
    throw new Error("Unauthorized");
  }
}
