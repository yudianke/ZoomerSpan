"use client";

// Read-aloud with the browser's free SpeechSynthesis API: one item (comic panel) at a time,
// reporting which item is being read so the UI can highlight it. No network, no API key.
import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { log, logError } from "@/lib/log";
import { announce, updateSettings, useA11ySettings } from "./settings";

export type ReadAloudState = "idle" | "playing" | "paused";

const synth = () => (typeof window !== "undefined" && "speechSynthesis" in window ? window.speechSynthesis : null);

/** Split into sentence-sized chunks: Chrome silently stops utterances longer than ~15 seconds. */
function chunk(text: string, max = 220): string[] {
  const sentences = text.match(/[^.!?。！？]+[.!?。！？]*\s*/g) ?? [text];
  const out: string[] = [];
  let buf = "";
  for (const s of sentences) {
    if (buf && buf.length + s.length > max) { out.push(buf.trim()); buf = ""; }
    buf += s;
  }
  if (buf.trim()) out.push(buf.trim());
  return out.length ? out : [text];
}

export function useReadAloud() {
  const { settings } = useA11ySettings();
  const rate = settings.rate;
  const supported = useSyncExternalStore(() => () => {}, () => synth() !== null, () => false);

  const [state, setState] = useState<ReadAloudState>("idle");
  const [index, setIndex] = useState(-1);
  const [voices, setVoices] = useState<SpeechSynthesisVoice[]>([]);
  const [voiceURI, setVoiceURI] = useState("");

  const items = useRef<string[]>([]);
  const token = useRef(0); // bumps on every restart/stop so stale utterance events are ignored
  const live = useRef<SpeechSynthesisUtterance | null>(null); // keep a reference: Chrome can garbage-collect a speaking utterance
  const rateRef = useRef(rate);
  const voiceRef = useRef(voiceURI);
  const posRef = useRef(-1);
  const again = useRef<(i: number) => void>(() => {}); // speakAt, for the end-of-item callback
  useEffect(() => { rateRef.current = rate; voiceRef.current = voiceURI; }, [rate, voiceURI]);

  // Voices load asynchronously in most browsers.
  useEffect(() => {
    const s = synth();
    if (!s) return;
    const read = () => setVoices(s.getVoices().filter((v) => v.lang.toLowerCase().startsWith("en")));
    read();
    s.addEventListener("voiceschanged", read);
    return () => s.removeEventListener("voiceschanged", read);
  }, []);

  const speakAt = useCallback((i: number) => {
    const s = synth();
    if (!s) return;
    const mine = ++token.current;
    s.cancel();
    if (i < 0 || i >= items.current.length) {
      posRef.current = -1;
      setIndex(-1);
      setState("idle");
      if (i >= items.current.length && items.current.length) announce("Finished reading.");
      return;
    }
    posRef.current = i;
    setIndex(i);
    setState("playing");
    const parts = chunk(items.current[i]);
    log("read aloud item", i, "chunks", parts.length, "rate", rateRef.current);
    const speakPart = (p: number) => {
      if (mine !== token.current) return;
      const u = new SpeechSynthesisUtterance(parts[p]);
      u.rate = rateRef.current;
      u.lang = document.documentElement.lang || "en";
      const v = s.getVoices().find((x) => x.voiceURI === voiceRef.current);
      if (v) { u.voice = v; u.lang = v.lang; }
      u.onend = () => {
        if (mine !== token.current) return;
        if (p + 1 < parts.length) speakPart(p + 1);
        else again.current(i + 1);
      };
      u.onerror = (e) => {
        if (mine !== token.current || e.error === "canceled" || e.error === "interrupted") return;
        logError("speech error", e.error);
        token.current++;
        posRef.current = -1;
        setState("idle");
        setIndex(-1);
        announce("Read aloud stopped because of an error.");
      };
      live.current = u;
      s.speak(u);
    };
    speakPart(0);
  }, []);
  useEffect(() => { again.current = speakAt; }, [speakAt]);

  const play = useCallback((texts: string[], from = 0) => {
    if (!synth() || !texts.length) return;
    items.current = texts;
    announce("Reading aloud.");
    speakAt(Math.min(Math.max(0, from), texts.length - 1));
  }, [speakAt]);

  const pause = useCallback(() => {
    const s = synth();
    if (!s || posRef.current < 0) return;
    s.pause();
    setState("paused");
    announce("Paused.");
  }, []);

  const resume = useCallback(() => {
    const s = synth();
    if (!s || posRef.current < 0) return;
    s.resume();
    setState("playing");
    announce("Resumed.");
  }, []);

  const stop = useCallback(() => {
    const s = synth();
    if (!s) return;
    const was = posRef.current >= 0;
    token.current++;
    s.cancel();
    posRef.current = -1;
    setIndex(-1);
    setState("idle");
    if (was) announce("Stopped.");
  }, []);

  const next = useCallback(() => { if (posRef.current >= 0) speakAt(Math.min(posRef.current + 1, items.current.length)); }, [speakAt]);
  const prev = useCallback(() => { if (posRef.current >= 0) speakAt(Math.max(0, posRef.current - 1)); }, [speakAt]);

  const setRate = useCallback((r: number) => {
    rateRef.current = r;
    updateSettings({ rate: r });
    if (posRef.current >= 0 && state === "playing") speakAt(posRef.current); // restart the current item at the new speed
  }, [speakAt, state]);

  // Stop speaking when the component goes away or the page is left.
  useEffect(() => {
    const s = synth();
    const off = () => s?.cancel();
    window.addEventListener("pagehide", off);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- a counter, read at cleanup on purpose
    return () => { window.removeEventListener("pagehide", off); token.current++; s?.cancel(); };
  }, []);

  return { supported, state, index, rate, setRate, voices, voiceURI, setVoiceURI, play, pause, resume, stop, next, prev };
}
export type ReadAloud = ReturnType<typeof useReadAloud>;
