import { api, type Catalog, type Connection, type ErDiagram } from "./api";
import { useLoad, type Loaded } from "./use-load";

export function schemaKey(connection: Connection): string {
  return `${connection.connection_id}:${connection.updated_at}`;
}

class ConnectionCache<T> {
  private readonly entries = new Map<string, Promise<T>>();

  constructor(private readonly load: (connectionId: number) => Promise<T>) {}

  get(connection: Connection): Promise<T> {
    const key = schemaKey(connection);
    const cached = this.entries.get(key);
    if (cached) return cached;
    const loading = this.load(connection.connection_id).catch((failure: unknown) => {
      this.entries.delete(key);
      throw failure;
    });
    this.entries.set(key, loading);
    return loading;
  }

  forget(connectionId: number): void {
    for (const key of this.entries.keys()) if (key.startsWith(`${connectionId}:`)) this.entries.delete(key);
  }
}

const catalogs = new ConnectionCache<Catalog>(api.schema);
const diagrams = new ConnectionCache<ErDiagram>(api.er);

export function forgetSchema(connectionId: number): void {
  catalogs.forget(connectionId);
  diagrams.forget(connectionId);
}

export function loadDiagram(connection: Connection): Promise<ErDiagram> {
  return diagrams.get(connection);
}

export function useCatalog(connection: Connection): Loaded<Catalog> {
  const catalog = useLoad(schemaKey(connection), () => catalogs.get(connection));
  return {
    ...catalog,
    retry: () => {
      forgetSchema(connection.connection_id);
      catalog.retry();
    }
  };
}
