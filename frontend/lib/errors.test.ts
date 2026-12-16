import { describe, expect, it } from "vitest";
import { ApiError } from "./api";
import { describeError, describeFailure } from "./errors";

describe("errors", () => {
  it("turns an error code into a sentence and keeps the raw message as details", () => {
    expect(describeError("host_not_found", "name resolution failed")).toEqual({
      title: "The server address could not be found.",
      action: "Check the address. For a database on this computer, use host.docker.internal.",
      details: "name resolution failed"
    });
  });

  it("uses the error code of a failed request", () => {
    const failure = new ApiError("raw", 502, "authentication_failed");
    expect(describeFailure(failure)).toMatchObject({
      title: "The user name or password is incorrect.",
      details: "raw"
    });
  });

  it("shows request errors as they are", () => {
    expect(describeFailure(new ApiError("Name exists", 409))).toEqual({ title: "Name exists" });
  });

  it.each([
    [new ApiError("raw", 500), "The server could not finish this request."],
    [new ApiError("raw", 503), "The AI service is not running."],
    [new TypeError("raw"), "The app could not be reached."]
  ])("hides the raw message of %s", (failure, title) => {
    const text = describeFailure(failure);
    expect(text.title).toBe(title);
    expect(text.details).toContain("raw");
  });
});
