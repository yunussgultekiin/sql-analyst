"use client";

import { useState } from "react";
import { api, type ConnectionTest, type ConnectionTestRequest } from "@/lib/api";
import { describeError, describeFailure, type ErrorText } from "@/lib/errors";
import { formatDuration } from "@/lib/format";

export function connectedText(success: ConnectionTest | null): string {
  return success ? `✓ Connected in ${formatDuration(success.elapsed_ms)}` : "";
}

export function useConnectionTest() {
  const [isTesting, setIsTesting] = useState(false);
  const [failure, setFailure] = useState<ErrorText | null>(null);
  const [success, setSuccess] = useState<ConnectionTest | null>(null);

  function clear() {
    setFailure(null);
    setSuccess(null);
  }

  async function test(request: ConnectionTestRequest) {
    clear();
    setIsTesting(true);
    try {
      const result = await api.testConnection(request);
      if (result.error_code) setFailure(describeError(result.error_code, result.message));
      else setSuccess(result);
    } catch (error) {
      setFailure(describeFailure(error));
    } finally {
      setIsTesting(false);
    }
  }

  return { isTesting, failure, success, test, clear, fail: setFailure };
}
