import { useCallback, useEffect, useRef, useState } from "react";

/** A camera session is opt-in and owns every stream, including late permissions. */
export function useStoryCamera(beforeRelease?: () => void) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const generation = useRef(0);
  const mounted = useRef(false);
  const beforeReleaseRef = useRef(beforeRelease);
  beforeReleaseRef.current = beforeRelease;
  const [stream, setStream] = useState<MediaStream | null>(null);
  const [requesting, setRequesting] = useState(false);
  const [error, setError] = useState("");
  const inFlight = useRef(false);

  const release = useCallback(() => {
    generation.current++;
    inFlight.current = false;
    beforeReleaseRef.current?.();
    streamRef.current?.getTracks().forEach(track => track.stop());
    streamRef.current = null;
    if (videoRef.current) videoRef.current.srcObject = null;
    if (mounted.current) { setStream(null); setRequesting(false); }
  }, []);

  const acquire = useCallback(async () => {
    if (!mounted.current || inFlight.current) return null;
    if (streamRef.current?.active) return streamRef.current;
    const id = ++generation.current;
    inFlight.current = true;
    setRequesting(true); setError("");
    try {
      if (!navigator.mediaDevices?.getUserMedia) throw new Error("Camera access is unavailable. Open the app on localhost and check permissions.");
      const next = await navigator.mediaDevices.getUserMedia({ video: true, audio: true });
      if (!mounted.current || id !== generation.current || document.hidden) {
        next.getTracks().forEach(track => track.stop());
        return null;
      }
      streamRef.current = next;
      setStream(next);
      if (videoRef.current) videoRef.current.srcObject = next;
      return next;
    } catch (cause) {
      if (mounted.current && id === generation.current) setError(cause instanceof Error ? cause.message : "Camera or microphone permission was denied.");
      return null;
    } finally {
      if (mounted.current && id === generation.current) { inFlight.current = false; setRequesting(false); }
    }
  }, []);

  useEffect(() => {
    mounted.current = true;
    const hide = () => { if (document.hidden) release(); };
    document.addEventListener("visibilitychange", hide);
    window.addEventListener("pagehide", release);
    return () => {
      mounted.current = false;
      release();
      document.removeEventListener("visibilitychange", hide);
      window.removeEventListener("pagehide", release);
    };
  }, [release]);
  return { videoRef, stream, requesting, error, acquire, release };
}
