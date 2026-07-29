import { state } from "./state.js";
import { apiErrorMessage } from "./api-error.js";

export class ApiError extends Error {
  constructor(message, status, authRevision) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.authRevision = authRevision;
  }
}

function requestHeaders() {
  const headers = { "Content-Type": "application/json" };
  if (state.apiKey) headers["X-API-Key"] = state.apiKey;
  if (state.sessionId) headers["X-Session-ID"] = state.sessionId;
  return headers;
}

export async function api(path, options = {}) {
  const authRevision = state.authRevision;
  let response;
  try {
    response = await fetch(path, {
      ...options,
      headers: {
        ...requestHeaders(),
        ...options.headers,
      },
    });
  } catch (error) {
    throw new ApiError(
      error?.message || "Không thể kết nối tới server.",
      0,
      authRevision,
    );
  }
  if (!response.ok) {
    const responseBody = await response.text();
    throw new ApiError(
      apiErrorMessage(responseBody, response.status),
      response.status,
      authRevision,
    );
  }
  return response.json();
}

export function isApiKeyFailure(error) {
  return (
    error?.status === 401 ||
    (error?.status === 503 && String(error.message).includes("API_KEY"))
  );
}
