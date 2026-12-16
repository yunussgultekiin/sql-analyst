import type { NextRequest } from "next/server";

export const dynamic = "force-dynamic";

const MISSING_CONFIGURATION = 500;
const BAD_GATEWAY = 502;

class BackendProxy {
  private static readonly excludedRequestHeaders = new Set([
    "host",
    "connection",
    "keep-alive",
    "proxy-authorization",
    "te",
    "trailer",
    "transfer-encoding",
    "upgrade",
    "content-length"
  ]);

  private static readonly excludedResponseHeaders = new Set([
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "trailer",
    "transfer-encoding",
    "upgrade",
    "content-length",
    "content-encoding"
  ]);

  private static readonly bodylessMethods = new Set(["GET", "HEAD"]);

  async forward(request: NextRequest, path: string[]): Promise<Response> {
    const backendUrl = process.env.BACKEND_INTERNAL_URL;
    if (!backendUrl) {
      return Response.json({ detail: "BACKEND_INTERNAL_URL is not set" }, { status: MISSING_CONFIGURATION });
    }
    const target = this.buildTarget(backendUrl, path, request.nextUrl.search);
    const body = BackendProxy.bodylessMethods.has(request.method) ? undefined : await request.arrayBuffer();
    try {
      const response = await fetch(target, {
        method: request.method,
        headers: this.filterHeaders(request.headers, BackendProxy.excludedRequestHeaders),
        body,
        redirect: "manual",
        cache: "no-store"
      });
      return new Response(response.body, {
        status: response.status,
        statusText: response.statusText,
        headers: this.filterHeaders(response.headers, BackendProxy.excludedResponseHeaders)
      });
    } catch {
      return Response.json({ detail: "Backend is unreachable" }, { status: BAD_GATEWAY });
    }
  }

  private buildTarget(backendUrl: string, path: string[], search: string): URL {
    const base = backendUrl.endsWith("/") ? backendUrl : `${backendUrl}/`;
    const target = new URL(path.map(encodeURIComponent).join("/"), base);
    target.search = search;
    return target;
  }

  private filterHeaders(source: Headers, excluded: Set<string>): Headers {
    const headers = new Headers();
    source.forEach((value, name) => {
      if (excluded.has(name.toLowerCase())) {
        return;
      }
      headers.append(name, value);
    });
    return headers;
  }
}

const proxy = new BackendProxy();

async function handle(request: NextRequest, context: RouteContext<"/api/[...path]">): Promise<Response> {
  const { path } = await context.params;
  return proxy.forward(request, path);
}

export const GET = handle;

export const HEAD = handle;

export const POST = handle;

export const PUT = handle;

export const PATCH = handle;

export const DELETE = handle;

export const OPTIONS = handle;
