import { ApiError, type ErrorCode } from "./api";

export type ErrorText = { title: string; action?: string; details?: string };

const SERVER_ERROR = 500;
const AI_UNAVAILABLE = 503;

const ERROR_TEXTS: Record<ErrorCode, ErrorText> = {
  password_required: { title: "This database needs a password.", action: "Enter the password and test again." },
  authentication_failed: { title: "The user name or password is incorrect.", action: "Check both and try again." },
  connection_failed: { title: "The server did not accept the connection.", action: "Check the server and port." },
  host_not_found: {
    title: "The server address could not be found.",
    action: "Check the address. For a database on this computer, use host.docker.internal."
  },
  database_not_found: { title: "This database could not be found.", action: "Check the database name or file path." },
  permission_denied: {
    title: "This user is not allowed to open the data.",
    action: "Check the database name and the permissions of the user."
  },
  unknown_object: {
    title: "A table or column was not found in this database.",
    action: "Check the names in the query."
  },
  syntax_error: { title: "The SQL could not be read.", action: "Check the SQL and run it again." },
  read_only: { title: "Only SELECT queries can run here. Nothing was changed.", action: "Rewrite it as a SELECT." },
  sensitive_column: { title: "This query uses a protected column.", action: "Remove the column and run it again." },
  query_timeout: { title: "The query took too long and was stopped.", action: "Add a filter or a smaller date range." },
  database_error: { title: "The database returned an error.", action: "Read the technical details, then try again." }
};

export function describeError(code: ErrorCode, details: string): ErrorText {
  return { ...ERROR_TEXTS[code], details };
}

export function describeFailure(failure: unknown): ErrorText {
  if (!(failure instanceof ApiError))
    return {
      title: "The app could not be reached.",
      action: "Check that it is running and try again.",
      details: String(failure)
    };
  if (failure.code) return describeError(failure.code, failure.message);
  if (failure.status < SERVER_ERROR) return { title: failure.message };
  if (failure.status === AI_UNAVAILABLE)
    return {
      title: "The AI service is not running.",
      action: "SQL still works. Start the AI service and try again.",
      details: failure.message
    };
  return {
    title: "The server could not finish this request.",
    action: "Try again in a moment.",
    details: failure.message
  };
}
