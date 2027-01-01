const isServer = typeof window === "undefined";

// Determine API URL based on environment and runtime context (Server vs Browser)
const serverApiUrl =
  process.env.SERVER_API_BASE_URL || "http://api:8000/api/v1";

// For client browser on localhost, connect directly to backend (http://localhost:8000/api/v1)
// to avoid Next.js's dev-proxy 30-second socket timeout on local Ollama generation.
const clientApiUrl =
  process.env.NEXT_PUBLIC_API_BASE_URL ||
  (typeof window !== "undefined" && window.location.hostname === "localhost"
    ? "http://localhost:8000/api/v1"
    : "/api/v1");

export const API_BASE_URL = (isServer ? serverApiUrl : clientApiUrl).replace(
  /\/$/,
  ""
);
