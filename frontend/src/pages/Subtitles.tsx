import { useMemo, useRef, useState, type ChangeEvent } from "react";
import { fmtSrtTime, parseSrtTime } from "../api/client";

const TIMING = /^(\s*)(\d+:\d{2}:\d{2}[,.]\d{1,3})(\s+-->\s+)(\d+:\d{2}:\d{2}[,.]\d{1,3})([ \t].*)?$/;

function readCues(text: string) {
  if (!text.trim()) return [];
  return text.trim().split(/\n[ \t]*\n+/).map((block, index) => {
    const lines = block.split("\n");
    const timingLine = /^\s*\d+\s*$/.test(lines[0]) ? 1 : 0;
    const match = lines[timingLine]?.match(TIMING);
    const start = match && parseSrtTime(match[2]);
    const end = match && parseSrtTime(match[4]);
    if (!match || start === null || end === null || end <= start || !lines.slice(timingLine + 1).join("\n").trim()) {
      throw new Error(`Check the timing and text in cue ${index + 1}.`);
    }
    return { lines, timingLine, match, start, end };
  });
}

export default function Subtitles() {
  const [text, setText] = useState("");
  const [filename, setFilename] = useState("");
  const [seconds, setSeconds] = useState("0");
  const [message, setMessage] = useState("");
  const currentImport = useRef(0);
  const { cues, error } = useMemo(() => {
    try {
      return { cues: readCues(text), error: "" };
    } catch (e) {
      return { cues: [], error: (e as Error).message };
    }
  }, [text]);

  const open = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.currentTarget.files?.[0];
    event.currentTarget.value = "";
    if (!file) return;
    const id = ++currentImport.current;
    try {
      const content = await file.text();
      if (id !== currentImport.current) return;
      setText(content.replace(/^\uFEFF/, "").replace(/\r\n?/g, "\n"));
      setFilename(file.name);
      setSeconds("0");
      setMessage("");
    } catch {
      if (id === currentImport.current) setMessage(`Couldn't open ${file.name}.`);
    }
  };

  const shift = () => {
    const offset = Math.round(Number(seconds) * 1000) / 1000;
    if (!Number.isFinite(offset) || !offset) return;
    if (cues.some(({ start }) => start + offset < -0.0005)) {
      setMessage("That shift would move a cue before 00:00:00,000.");
      return;
    }
    setText(cues.map(({ lines, timingLine, match, start, end }) => {
      const updated = [...lines];
      updated[timingLine] = `${match[1]}${fmtSrtTime(start + offset)}${match[3]}${fmtSrtTime(end + offset)}${match[5] ?? ""}`;
      return updated.join("\n");
    }).join("\n\n") + "\n");
    setMessage(`Shifted ${cues.length} ${cues.length === 1 ? "cue" : "cues"} by ${offset} seconds.`);
    setSeconds("0");
  };

  const download = () => {
    const url = URL.createObjectURL(new Blob([text.trimEnd() + "\n"], { type: "application/x-subrip;charset=utf-8" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = filename ? `${filename.replace(/\.srt$/i, "")}-edited.srt` : "subtitles.srt";
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  };

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <header>
        <h1 className="text-2xl font-semibold">Subtitle Editor</h1>
        <p className="mt-1 text-sm text-zinc-400">Open an SRT file or paste subtitles to edit and retime them in your browser.</p>
      </header>
      <section className="card space-y-4">
        <div className="flex flex-wrap items-center gap-3">
          <label className="text-sm text-zinc-300">
            <span className="sr-only">Open SRT file</span>
            <input type="file" accept=".srt,application/x-subrip,text/plain" onChange={open}
              className="max-w-full text-xs file:mr-2 file:cursor-pointer file:rounded-md file:border-0 file:bg-zinc-700 file:px-3 file:py-2 file:text-sm file:text-white" />
          </label>
          {filename && <span className="break-all text-xs text-zinc-400">{filename}</span>}
          <button className="btn sm:ml-auto" disabled={!cues.length} onClick={download}>Download SRT</button>
        </div>
        <label className="block space-y-2">
          <span className="text-sm font-medium">SRT text</span>
          <textarea className="input block min-h-72 w-full font-mono" rows={14} spellCheck={false} value={text}
            placeholder={"1\n00:00:01,000 --> 00:00:03,000\nSubtitle text"}
            onChange={(e) => { currentImport.current++; setText(e.target.value); setMessage(""); }} />
        </label>
        <p role="status" className={`text-sm ${error ? "text-red-300" : "text-zinc-400"}`}>
          {error || message || (cues.length ? `${cues.length} ${cues.length === 1 ? "cue" : "cues"}` : "No subtitles loaded")}
        </p>
        <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); shift(); }}>
          <label className="flex flex-col gap-1 text-xs text-zinc-400">Shift all cues (seconds)
            <input type="number" step="0.001" className="input w-40" value={seconds} onChange={(e) => setSeconds(e.target.value)} />
          </label>
          <button className="btn-ghost" disabled={!cues.length || !Number(seconds)}>Apply shift</button>
          <span className="self-center text-xs text-zinc-400">Use a negative value to move cues earlier.</span>
        </form>
      </section>
    </div>
  );
}
