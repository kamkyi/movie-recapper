import { useEffect, useRef } from "react";
import type { Job } from "./client";

export type StepEvent = {
  type: "step";
  job_id: number;
  id: number;
  step: string;
  status: string;
  progress: number;
  message: string;
  started_at?: string | null;
  finished_at?: string | null;
};
export type JobEvent = { type: "job"; job: Job };
export type ServerEvent = StepEvent | JobEvent | { type: "ping" } | { type: "job_note"; job_id: number; note: string };

/** Live job/step events over the WebSocket, reconnecting if the server restarts. */
export function useEvents(onEvent: (e: ServerEvent) => void) {
  const handler = useRef(onEvent);
  handler.current = onEvent;

  useEffect(() => {
    let ws: WebSocket | null = null;
    let closed = false;
    let retry: ReturnType<typeof setTimeout>;

    const connect = () => {
      const proto = location.protocol === "https:" ? "wss" : "ws";
      ws = new WebSocket(`${proto}://${location.host}/ws`);
      ws.onmessage = (m) => handler.current(JSON.parse(m.data));
      ws.onclose = () => {
        if (!closed) retry = setTimeout(connect, 1500);
      };
    };
    connect();
    return () => {
      closed = true;
      clearTimeout(retry);
      ws?.close();
    };
  }, []);
}
