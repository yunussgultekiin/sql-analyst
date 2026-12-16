import { execFileSync } from "node:child_process";
import { join } from "node:path";

function compose(...args: string[]) {
  const file = join(__dirname, "docker-compose.yml");
  execFileSync("docker", ["compose", "--file", file, ...args], { stdio: "inherit" });
}

export default function startStack() {
  compose("down");
  compose("up", "--build", "--wait");
  return () => compose("down");
}
