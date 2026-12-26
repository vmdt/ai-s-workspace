import createClient from "openapi-fetch";
import type { paths } from "./schema";

/** For client components. Calls go to this origin, and proxy.ts passes them on. */
export const api = createClient<paths>();
