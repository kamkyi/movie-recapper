import assert from "node:assert/strict";
import { spawn, execFileSync } from "node:child_process";
import { once } from "node:events";
import { mkdtemp, readFile, rm, stat } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { after, before, test } from "node:test";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

const root = fileURLToPath(new URL("../../", import.meta.url));
let data, browser, server, baseURL;
let serverLog = "";

before(async () => {
  data = await mkdtemp(join(tmpdir(), "recapper-e2e-"));
  const env = {
    ...process.env,
    RECAP_DATA_DIR: join(data, "app"),
    RECAP_MODELS_DIR: join(data, "models"),
    RECAP_SECRETS_BACKEND: "memory",
    OLLAMA_HOST: "http://127.0.0.1:9",
    ANTHROPIC_API_KEY: "", OPENAI_API_KEY: "", GEMINI_API_KEY: "", DID_API_KEY: "", PEXELS_API_KEY: "", PIXABAY_API_KEY: "",
    PYTHONPATH: join(root, "backend"),
  };
  const python = process.env.RECAP_E2E_PYTHON;
  const script = "frontend/e2e/server.py";
  server = spawn(python ?? "uv", python ? [script] : ["run", "--no-sync", "--no-cache", "python", script], {
    cwd: root, env, stdio: ["ignore", "ignore", "pipe"],
  });
  baseURL = await new Promise((resolve, reject) => {
    const timeout = setTimeout(() => reject(new Error(`Server startup timed out.\n${serverLog}`)), 15000);
    const finish = (callback, value) => { clearTimeout(timeout); callback(value); };
    server.once("error", (error) => finish(reject, error));
    server.once("exit", (code) => finish(reject, new Error(`Server exited (${code}).\n${serverLog}`)));
    server.stderr.setEncoding("utf8").on("data", (chunk) => {
      serverLog += chunk;
      const url = serverLog.match(/Uvicorn running on (http:\/\/127\.0\.0\.1:\d+)/)?.[1];
      if (url) finish(resolve, url);
    });
  });
  browser = await chromium.launch();
}, { timeout: 25000 });

after(async () => {
  try {
    await browser?.close();
  } finally {
    if (server?.pid && server.exitCode === null && server.signalCode === null) {
      const exited = once(server, "exit");
      server.kill();
      const kill = setTimeout(() => server.kill("SIGKILL"), 4000);
      try { await exited; } finally { clearTimeout(kill); }
    }
    if (data) await rm(data, { recursive: true, force: true });
  }
});

async function openPage(t, viewport) {
  const context = await browser.newContext({ baseURL, viewport });
  t.after(() => context.close());
  const page = await context.newPage();
  page.setDefaultTimeout(10000);
  await page.goto("/");
  return page;
}

async function waitForJob(page, success, timeout) {
  try {
    await success.or(page.getByText("Failed", { exact: true })).first().waitFor({ timeout });
    assert.ok(await success.isVisible());
  } catch (error) {
    const jobs = await page.request.get("/api/projects/browser-recap/jobs");
    throw new Error(`The dashboard did not show a successful job.\n${await jobs.text()}\n${serverLog}`, { cause: error });
  }
}

test("the launcher and utility links work on a narrow screen", async (t) => {
  const page = await openPage(t, { width: 390, height: 844 });
  const { version } = JSON.parse(await readFile(join(root, "frontend", "package.json"), "utf8"));
  const api = await page.request.get("/openapi.json");
  assert.equal((await api.json()).info.version, version);
  await page.getByRole("link", { name: /Movie Recapper/ }).waitFor();
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await page.getByRole("link", { name: /Movie Recapper/ }).click();
  await page.getByRole("heading", { name: "Projects" }).waitFor();
  await page.getByRole("link", { name: /Home/ }).click();
  await page.getByRole("link", { name: "System" }).click();
  await page.getByRole("heading", { name: "System" }).waitFor();
});

test("StoryMaker creates a project and opens the script, preparation, and record flow", async (t) => {
  const page = await openPage(t, { width: 390, height: 844 });
  await page.getByRole("link", { name: /StoryMaker/ }).click();
  await page.getByRole("heading", { name: "Tell a story worth watching." }).waitFor();
  await page.getByRole("button", { name: "Create a story" }).click();
  await page.getByLabel("Project title").fill("A brave little story");
  await page.getByLabel("Story idea or existing draft").fill("My unchanged story draft.");
  await page.getByRole("button", { name: /Continue to camera setup/ }).click();
  await page.getByRole("heading", { name: "Set your stage" }).waitFor();
  await page.getByText("My unchanged story draft.", { exact: true }).waitFor();
  await page.getByRole("button", { name: /Start recording/ }).click();
  await page.getByRole("heading", { name: "Tell it naturally" }).waitFor();
  await page.getByRole("button", { name: "Save and exit" }).click();
  await page.getByRole("button", { name: "Projects" }).click();
  await page.getByRole("heading", { name: "Your stories" }).waitFor();
  await page.getByText("A brave little story", { exact: true }).waitFor();
});

test("StoryMaker scopes previews, late renders, refresh and confirmed deletion to a project", async (t) => {
  const page = await openPage(t);
  const makeProject = (id) => ({ id, title: `Isolation ${id}`, idea: "My story", status: "Review", updated_at: new Date().toISOString(), scenes: [], recordings: [{ id: `take-${id}`, file: "take.webm" }], render: null });
  let projects = [makeProject("A"), makeProject("B")];
  let release, started;
  let pollStarted, releasePoll;
  let holdPoll = false;
  let renderNumber = 0;
  let deleteCalls = 0;
  let failDelete = false;
  await page.route("**/api/story-maker/projects**", async route => {
    const url = new URL(route.request().url());
    const parts = url.pathname.split("/");
    const id = parts[4];
    const project = projects.find(p => p.id === id);
    const send = (body, status = 200) => route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
    if (route.request().method() === "DELETE") {
      deleteCalls++;
      assert.equal(url.searchParams.get("confirmed"), "true");
      if (failDelete) return send({ detail: "Storage deletion failed; retry" }, 503);
      projects = projects.filter(p => p.id !== id);
      return send({ deleted: true });
    }
    if (parts[5] === "render") {
      project.render = { status: "rendering", projectId: id };
      started?.();
      await new Promise(resolve => { release = resolve; });
      project.render = { status: "done", projectId: id, renderId: `version-${++renderNumber}`, provider: "fixture", original_preserved: true };
      return send(project.render);
    }
    if (parts[5] === "rendered") return route.fulfill({ status: 200, contentType: "video/mp4", body: Buffer.alloc(0) });
    if (id === "A" && !parts[5] && route.request().method() === "GET" && holdPoll) {
      pollStarted?.();
      await new Promise(resolve => { releasePoll = resolve; });
      holdPoll = false;
      project.render = { status: "done", projectId: "A", renderId: "polled-version" };
    }
    if (route.request().method() === "PUT") Object.assign(project, route.request().postDataJSON());
    return send(project || projects);
  });
  await page.getByRole("link", { name: /StoryMaker/ }).click();
  const open = async id => {
    await page.getByRole("button", { name: "Projects", exact: true }).click();
    await page.getByRole("heading", { name: `Isolation ${id}`, exact: true }).click();
    await page.getByRole("button", { name: "Render", exact: true }).click();
  };
  const begin = async () => {
    const entered = new Promise(resolve => { started = resolve; });
    await page.getByRole("button", { name: "Render YouTube video", exact: true }).click();
    await entered;
    assert.equal(await page.locator("main video").count(), 0);
  };
  await open("A"); await begin(); release();
  const download = page.getByRole("link", { name: "Download final MP4" });
  await download.waitFor();
  const firstUrl = await download.getAttribute("href");
  assert.match(firstUrl, /projects\/A\/rendered\?render_id=version-1/);
  await begin(); release();
  await page.waitForFunction(() => document.querySelector("main video")?.src.includes("version-2"));
  assert.notEqual(await download.getAttribute("href"), firstUrl);
  await page.reload();
  await page.waitForFunction(() => document.querySelector("main video")?.src.includes("version-2"));
  await open("B"); assert.equal(await page.locator("main video").count(), 0);
  await open("A"); await begin();
  await open("B");
  const completed = page.waitForResponse(response => response.url().endsWith("/A/render"));
  release(); await completed;
  await page.getByRole("button", { name: "Render YouTube video", exact: true }).waitFor();
  assert.equal(await page.locator("main video").count(), 0);
  projects[0].render = { status: "rendering", projectId: "A" };
  await open("A");
  holdPoll = true;
  const polling = new Promise(resolve => { pollStarted = resolve; });
  await page.reload(); await polling;
  await open("B");
  const polled = page.waitForResponse(response => response.url().endsWith("/projects/A"));
  releasePoll(); await polled;
  assert.equal(await page.locator("main video").count(), 0);
  await page.getByRole("button", { name: "Projects", exact: true }).click();
  const requestDelete = async () => {
    await page.getByRole("button", { name: "Project options for Isolation A", exact: true }).click();
    await page.getByRole("menuitem", { name: "Delete project", exact: true }).click();
  };
  await requestDelete();
  await page.getByRole("dialog").getByRole("button", { name: "Cancel", exact: true }).click();
  assert.equal(deleteCalls, 0);
  failDelete = true;
  await requestDelete();
  await page.getByRole("dialog").getByRole("button", { name: "Delete project", exact: true }).click();
  await page.getByRole("alert").filter({ hasText: "Storage deletion failed" }).waitFor();
  assert.ok(await page.getByRole("heading", { name: "Isolation A", exact: true }).isVisible());
  failDelete = false;
  await page.getByRole("dialog").getByRole("button", { name: "Delete project", exact: true }).click();
  await page.getByRole("heading", { name: "Isolation A", exact: true }).waitFor({ state: "detached" });
  await page.reload();
  await page.getByRole("heading", { name: "Isolation B", exact: true }).waitFor();
  assert.equal(await page.getByRole("heading", { name: "Isolation A", exact: true }).count(), 0);
});

test("StoryMaker three-dot menu deletes real local files only after confirmation", async (t) => {
  const page = await openPage(t, { width: 390, height: 844 });
  const create = async title => (await (await page.request.post("/api/story-maker/projects", { data: { title } })).json());
  const project = await create("Delete local fixture");
  const other = await create("Keep local fixture");
  await page.request.post(`/api/story-maker/projects/${project.id}/recordings`, { multipart: { file: { name: "original.webm", mimeType: "video/webm", buffer: Buffer.from("owned fixture") } } });
  const folder = join(data, "app", "storymaker", project.id);
  await page.getByRole("link", { name: /StoryMaker/ }).click();
  const menu = page.getByRole("button", { name: "Project options for Delete local fixture", exact: true });
  await menu.click();
  await page.keyboard.press("Escape");
  assert.equal(await page.getByRole("menu").count(), 0);
  await menu.click();
  await page.getByRole("menuitem", { name: "Delete project" }).click();
  const dialog = page.getByRole("dialog");
  assert.match(await dialog.innerText(), /local files/);
  assert.doesNotMatch(await dialog.innerText(), /Google Drive/);
  await dialog.getByRole("button", { name: "Cancel", exact: true }).click();
  assert.ok((await stat(folder)).isDirectory());
  await menu.click();
  await page.getByRole("menuitem", { name: "Delete project" }).click();
  await dialog.getByRole("button", { name: "Delete project", exact: true }).click();
  await dialog.waitFor({ state: "detached" });
  await assert.rejects(stat(folder), { code: "ENOENT" });
  assert.ok((await stat(join(data, "app", "storymaker", other.id))).isDirectory());
  assert.equal(await page.evaluate(id => localStorage.getItem(`movie-recapper.story-maker.projects.${id}`), project.id), null);
  await page.reload();
  await page.getByRole("heading", { name: "Keep local fixture", exact: true }).waitFor();
  assert.equal(await page.getByRole("heading", { name: "Delete local fixture", exact: true }).count(), 0);
});

test("StoryMaker releases preview, delayed permissions, recording and hidden-tab devices", async (t) => {
  const page = await openPage(t);
  await page.evaluate(() => {
    window.cameraStreams = [];
    window.cameraRequests = 0;
    window.cameraDelay = false;
    window.deliverCamera = null;
    navigator.mediaDevices.getUserMedia = async () => {
      window.cameraRequests++;
      if (window.cameraDelay) await new Promise(resolve => { window.deliverCamera = resolve; });
      const canvas = document.createElement("canvas");
      canvas.width = 160; canvas.height = 90;
      const ctx = canvas.getContext("2d");
      const video = canvas.captureStream(10);
      const audio = new AudioContext();
      const destination = audio.createMediaStreamDestination();
      const stream = new MediaStream([...video.getTracks(), ...destination.stream.getTracks()]);
      const paint = () => { ctx.fillStyle = "#223344"; ctx.fillRect(0, 0, 160, 90); if (stream.active) requestAnimationFrame(paint); else void audio.close(); };
      requestAnimationFrame(paint);
      window.cameraStreams.push(stream);
      return stream;
    };
  });
  const off = () => page.waitForFunction(() => window.cameraStreams.every(s => s.getTracks().every(t => t.readyState === "ended")));
  await page.getByRole("link", { name: /StoryMaker/ }).click();
  await page.getByRole("button", { name: /New video project/ }).click();
  await page.getByLabel("Story idea or existing draft").fill("Camera lifecycle test.");
  await page.getByRole("button", { name: /Continue to camera setup/ }).click();
  await page.getByRole("heading", { name: "Set your stage" }).waitFor();
  assert.equal(await page.evaluate(() => window.cameraRequests), 0);
  await page.getByRole("button", { name: "Enable camera preview", exact: true }).click();
  await page.getByRole("button", { name: "Turn off camera preview", exact: true }).waitFor();
  await page.getByRole("button", { name: "Script", exact: true }).click();
  await off();
  await page.getByRole("button", { name: "Prepare", exact: true }).click();
  await page.evaluate(() => { window.cameraDelay = true; });
  await page.getByRole("button", { name: "Enable camera preview", exact: true }).click();
  await page.waitForFunction(() => !!window.deliverCamera);
  await page.getByRole("button", { name: "Projects", exact: true }).click();
  await page.evaluate(() => { window.deliverCamera(); window.cameraDelay = false; });
  await page.waitForFunction(() => window.cameraStreams.length === 2);
  await off();
  await page.getByRole("button", { name: "Prepare", exact: true }).click();
  await page.getByRole("button", { name: "Enable camera preview", exact: true }).click();
  await page.getByRole("button", { name: "Turn off camera preview", exact: true }).waitFor();
  await page.evaluate(() => { Object.defineProperty(document, "hidden", { configurable: true, get: () => true }); document.dispatchEvent(new Event("visibilitychange")); });
  await off();
  await page.evaluate(() => { delete document.hidden; document.dispatchEvent(new Event("visibilitychange")); });
  assert.equal(await page.evaluate(() => window.cameraRequests), 3);
  await page.getByRole("button", { name: /Start recording/ }).click();
  await page.getByRole("heading", { name: "Tell it naturally" }).waitFor();
  assert.equal(await page.evaluate(() => window.cameraRequests), 3);
  await page.getByRole("button", { name: /Start recording/ }).click();
  await page.getByRole("button", { name: /Stop and save original/ }).waitFor();
  await page.waitForFunction(() => document.querySelector("main video")?.readyState >= 2);
  await page.getByRole("button", { name: /Stop and save original/ }).click();
  await off();
  await page.getByRole("heading", { name: "Make the good take great" }).waitFor();
  await page.getByRole("button", { name: "Record", exact: true }).click();
  await page.getByRole("button", { name: "Save and exit", exact: true }).click();
  await page.getByRole("heading", { name: "Your stories", exact: true }).waitFor();
  await off();
  await page.getByRole("button", { name: "Prepare", exact: true }).click();
  await page.getByRole("button", { name: "Enable camera preview", exact: true }).click();
  await page.getByRole("button", { name: "Turn off camera preview", exact: true }).waitFor();
  await page.getByRole("link", { name: "System", exact: true }).click();
  await off();
});

for (const provider of ["Ollama", "Gemini"]) {
  for (const outcome of ["success", "failure", "pending"]) {
    test(`StoryMaker ${provider} ${outcome} does not block Continue`, async (t) => {
      const page = await openPage(t);
      await page.getByRole("link", { name: /StoryMaker/ }).click();
      await page.getByRole("button", { name: /New video project/ }).click();
      await page.getByLabel("Story idea or existing draft").fill("Original draft, exactly as written.");
      let release;
      const gate = new Promise((resolve) => { release = resolve; });
      await page.route("**/refine", async (route) => {
        if (outcome === "pending") await gate;
        await route.fulfill({ status: outcome === "failure" ? 502 : 200, contentType: "application/json", body: JSON.stringify(outcome === "failure" ? { detail: "Unavailable" } : { text: "Refined dialogue.", provider: provider.toLowerCase() }) });
      });
      await page.getByRole("button", { name: `Refine with ${provider}` }).click();
      if (outcome === "success") await page.getByLabel("Dialogue 1").filter({ visible: true }).waitFor();
      if (outcome === "success") await page.waitForFunction(() => document.querySelector('[aria-label="Dialogue 1"]')?.value === "Refined dialogue.");
      if (outcome === "failure") await page.getByText(/Refinement failed/).waitFor();
      await page.getByRole("button", { name: /Continue to camera setup/ }).click();
      await page.getByRole("heading", { name: "Set your stage" }).waitFor();
      await page.getByText(outcome === "success" ? "Refined dialogue." : "Original draft, exactly as written.", { exact: true }).waitFor();
      release();
    });
  }
}

test("settings search finds advanced options, saves per section and resets defaults", async (t) => {
  const page = await openPage(t);
  await page.getByRole("link", { name: "Settings" }).click();
  await page.getByRole("heading", { name: "Story & narration" }).waitFor();
  const count = page.getByRole("spinbutton", { name: "Clips in the recap" });
  await count.fill("8");
  await page.getByRole("link", { name: "Voice", exact: true }).click();
  await page.getByRole("heading", { name: "Voice", exact: true }).waitFor();
  assert.ok(await page.getByRole("button", { name: "Save defaults" }).isDisabled());
  await page.getByRole("link", { name: /Story & narration/ }).click();
  await count.waitFor();
  assert.equal(await count.inputValue(), "8");
  await page.getByRole("searchbox", { name: "Search settings" }).fill("characters / second");
  await page.getByRole("button", { name: /Narration speed/ }).click();
  const speed = page.getByRole("spinbutton", { name: /Narration speed/ });
  await speed.waitFor();
  await speed.fill("15.5");
  await page.getByRole("button", { name: "Save defaults" }).click();
  await page.getByRole("status").filter({ hasText: "Saved." }).waitFor();
  await page.reload();
  assert.equal(await speed.inputValue(), "15.5");
  assert.equal(await count.inputValue(), "8");
  await page.getByRole("button", { name: /Reset Narration speed/ }).click();
  await page.getByRole("status").filter({ hasText: "Saved." }).waitFor();
  assert.equal(await speed.inputValue(), "14.3");
  await page.getByRole("searchbox", { name: "Search settings" }).fill("opening hook strategy");
  await page.getByRole("button", { name: /Opening hook strategy/ }).click();
  const hook = page.getByRole("combobox", { name: "Opening hook strategy" });
  await hook.selectOption("conflict");
  await page.getByRole("button", { name: "Save defaults" }).click();
  await page.getByRole("status").filter({ hasText: "Saved." }).waitFor();
  await page.reload();
  await page.getByRole("searchbox", { name: "Search settings" }).fill("opening hook strategy");
  await page.getByRole("button", { name: /Opening hook strategy/ }).click();
  assert.equal(await page.getByRole("combobox", { name: "Opening hook strategy" }).inputValue(), "conflict");
  await page.getByRole("searchbox", { name: "Search settings" }).fill("narration language");
  await page.getByRole("button", { name: /Narration language/ }).click();
  const narrationLanguage = page.getByRole("combobox", { name: "Narration language" });
  await narrationLanguage.selectOption("Thai");
  assert.equal(await narrationLanguage.inputValue(), "Thai");
});

test("the standalone editor opens, retimes and downloads a subtitle file", async (t) => {
  const page = await openPage(t);
  await page.getByRole("link", { name: /Subtitle Editor/ }).click();
  await page.getByLabel("Open SRT file").setInputFiles({
    name: "sample.srt", mimeType: "application/x-subrip",
    buffer: Buffer.from("\uFEFF1\r\n00:00:01,000 --> 00:00:02,500\r\nမင်္ဂလာပါ\r\n"),
  });
  await page.getByRole("status").filter({ hasText: "1 cue" }).waitFor();
  const offset = page.getByRole("spinbutton", { name: "Shift all cues (seconds)" });
  await offset.fill("-2");
  await page.getByRole("button", { name: "Apply shift" }).click();
  await page.getByRole("status").filter({ hasText: "before 00:00:00,000" }).waitFor();
  await offset.fill("0.5");
  await page.getByRole("button", { name: "Apply shift" }).click();
  await page.getByRole("status").filter({ hasText: "Shifted 1 cue" }).waitFor();
  const downloaded = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download SRT" }).click();
  const file = await downloaded;
  assert.equal(file.suggestedFilename(), "sample-edited.srt");
  assert.equal(await readFile(await file.path(), "utf8"), "1\n00:00:01,500 --> 00:00:03,000\nမင်္ဂလာပါ\n");
});

test("Movie Recapper analyzes and renders a synthetic video from the browser", { timeout: 90000 }, async (t) => {
  const page = await openPage(t);
  const video = join(data, "synthetic.mp4");
  execFileSync("ffmpeg", ["-nostdin", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=12:duration=16",
    "-f", "lavfi", "-i", "sine=frequency=440:duration=16", "-c:v", "libx264", "-c:a", "aac", "-shortest", video]);
  await page.getByRole("link", { name: /Movie Recapper/ }).click();
  await page.getByPlaceholder("Project name").fill("Browser recap");
  await page.getByPlaceholder(/paste a path/).fill(video);
  await page.getByRole("button", { name: "Create" }).click();
  await page.waitForURL("**/p/browser-recap");
  const config = await page.request.put("/api/projects/browser-recap/config", {
    data: {
      encoder: "x264", resolution: 720, tracking: "center", subtitle_cover: "off", look_scenes: false,
      segments: 2, target_minutes: 0.5,
    },
  });
  assert.ok(config.ok(), await config.text());

  await page.getByText("Advanced: run single steps").click();
  await page.getByRole("combobox", { name: "Transcription engine" }).selectOption("fixture");
  await page.getByRole("button", { name: /Scan & analyze/ }).click();
  await waitForJob(page, page.getByText("Analysis done.", { exact: false }), 25000);
  await page.getByRole("button", { name: /Go to Story/ }).click();
  await page.getByRole("combobox", { name: "Look", exact: true }).first().selectOption("pastel");
  await page.getByRole("combobox", { name: "Camera", exact: true }).first().selectOption("pan_right");
  await page.getByRole("button", { name: "Preview style" }).first().click();
  await page.locator('video[src^="blob:"]').waitFor();
  await page.getByRole("button", { name: "Save design" }).click();
  await page.getByText(/Saved\. Voice and pictures/).waitFor();
  await page.getByRole("button", { name: "Subtitles", exact: true }).click();
  await page.getByText("The story begins.", { exact: true }).first().waitFor();
  await page.getByRole("button", { name: /Recap now/ }).click();
  await waitForJob(page, page.getByText("Your recap is ready."), 40000);
  await page.getByRole("button", { name: "Watch" }).click();
  const downloaded = page.waitForEvent("download");
  await page.getByRole("link", { name: "Download", exact: true }).click();
  const file = await downloaded;
  const path = await file.path();
  assert.ok((await stat(path)).size > 1024);
  const { streams } = JSON.parse(execFileSync("ffprobe", ["-v", "error", "-show_streams", "-of", "json", path], { encoding: "utf8" }));
  assert.ok(streams.some((stream) => stream.codec_type === "video" && stream.height > stream.width));
  assert.ok(streams.some((stream) => stream.codec_type === "audio"));
});

test("Studio renders an offline recording with a styled cutaway and Burmese captions", { timeout: 60000 }, async (t) => {
  const page = await openPage(t);
  const photo = join(data, "portrait.png");
  const audio = join(data, "speech-fixture.wav");
  execFileSync("ffmpeg", ["-nostdin", "-loglevel", "error", "-f", "lavfi", "-i", "color=teal:s=320x400",
    "-frames:v", "1", "-threads", "1", photo]);
  execFileSync("ffmpeg", ["-nostdin", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=450:duration=2", audio]);
  await page.getByRole("link", { name: /Lip Sync Studio/ }).click();
  await page.getByRole("heading", { name: "Lip Sync Studio" }).waitFor();
  const engine = page.getByLabel("Lip sync engine");
  assert.equal(await engine.inputValue(), "local");
  await page.getByLabel("Portrait", { exact: true }).setInputFiles(photo);
  await page.getByLabel("Speech source").selectOption("recording");
  await page.getByLabel("Voice recording").setInputFiles(audio);
  await page.getByText("Draft dialogue from a title or idea", { exact: true }).click();
  await page.getByLabel("Title or brief").fill("Welcome to the story");
  await page.getByRole("button", { name: "Draft dialogue", exact: true }).click();
  await page.getByText(/Draft ready/).waitFor();
  assert.equal(await page.getByLabel("Dialogue", { exact: true }).inputValue(), "မင်္ဂလာပါ။");
  await page.getByLabel("Aspect ratio").selectOption("1:1");
  await page.getByText("Cutaways & animation", { exact: true }).click();
  await page.getByRole("button", { name: "Suggest edits from dialogue" }).click();
  await page.getByText("Based on the dialogue and portrait").waitFor();
  assert.equal(await page.getByLabel("Color filter").inputValue(), "pastel");
  assert.equal(await page.getByLabel("Cutaway card text").inputValue(), "ဇာတ်လမ်း");
  await page.getByRole("button", { name: "Render video" }).click();
  const download = page.getByRole("link", { name: "Download MP4" });
  await download.or(page.getByRole("alert").first()).waitFor({ timeout: 25000 });
  assert.ok(await download.isVisible(), await page.getByRole("alert").allTextContents());
  const downloaded = page.waitForEvent("download");
  await download.click();
  const video = await (await downloaded).path();
  const { streams } = JSON.parse(execFileSync("ffprobe", ["-v", "error", "-show_streams", "-of", "json", video], { encoding: "utf8" }));
  assert.ok(streams.some((s) => s.codec_type === "video" && s.width === 720 && s.height === 720));
  const captions = await page.request.get(await page.getByRole("link", { name: "Download SRT" }).getAttribute("href"));
  assert.match(await captions.text(), /မင်္ဂလာပါ/);
});
