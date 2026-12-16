import type { Connection, ConnectionTestRequest, DatabaseType } from "@/lib/api";

export const SQLITE_CODE = "sqlite";
const DEFAULT_TYPE = "postgresql";
const MAX_PORT = 65535;

export type ConnectionFields = {
  database_type: string;
  name: string;
  host: string;
  port: string | null;
  database_name: string;
  username: string;
  password: string;
};

export type FieldErrors = Partial<Record<keyof ConnectionFields, string>>;

export function initialFields(connection: Connection | null): ConnectionFields {
  return {
    database_type: connection?.database_type ?? DEFAULT_TYPE,
    name: connection?.name ?? "",
    host: connection?.host ?? "",
    port: connection?.port?.toString() ?? null,
    database_name: connection?.database_name ?? "",
    username: connection?.username ?? "",
    password: ""
  };
}

export function shownPort(fields: ConnectionFields, types: DatabaseType[]): string {
  const type = types.find((item) => item.code === fields.database_type);
  return fields.port ?? type?.default_port?.toString() ?? "";
}

export function toSettings(fields: ConnectionFields, port: string): Omit<ConnectionTestRequest, "connection_id"> {
  const isFile = fields.database_type === SQLITE_CODE;
  return {
    database_type: fields.database_type,
    host: isFile ? null : fields.host.trim(),
    port: isFile ? null : Number(port),
    database_name: fields.database_name.trim(),
    username: isFile ? null : fields.username.trim() || null,
    password: isFile ? null : fields.password || null
  };
}

function isPort(value: string): boolean {
  return /^\d+$/.test(value) && Number(value) >= 1 && Number(value) <= MAX_PORT;
}

export function findErrors(fields: ConnectionFields, port: string): FieldErrors {
  const isFile = fields.database_type === SQLITE_CODE;
  const errors: FieldErrors = {};
  if (!isFile && !fields.host.trim()) errors.host = "Enter the server address.";
  if (!isFile && !isPort(port)) errors.port = `Enter a port from 1 to ${MAX_PORT}.`;
  if (!fields.database_name.trim()) errors.database_name = isFile ? "Enter the file path." : "Enter the database name.";
  return errors;
}
