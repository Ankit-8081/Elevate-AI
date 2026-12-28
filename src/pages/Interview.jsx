import React, { useState, useEffect, useRef, lazy, Suspense } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import {
  Video,
  VideoOff,
  Sparkles,
  Mic,
  Square,
  ChevronRight,
  Lightbulb,
  RotateCcw,
  Briefcase,
  Search,
  Code2
} from 'lucide-react';
import Sidebar from '../components/sidebar';
import Reply from '../components/Reply';
import { LANGUAGES, NEW_CODE, codeOf } from '../components/languages';

const API = import.meta.env.VITE_API_BASE_URL;
const CodeRunner = lazy(() => import('../components/CodeRunner')); // only loaded when the editor opens
const Badge = ({ children, variant = 'default' }) => {
  const styles = {
    default: "bg-white/10 text-slate-300",
    success: "bg-emerald-500/10 text-emerald-400 border border-emerald-500/20",
    warning: "bg-amber-500/10 text-amber-400 border border-amber-500/20",
  };
  return (
    <span className={`px-2 py-0.5 rounded-full text-[10px] font-medium ${styles[variant]}`}>
      {children}
    </span>
  );
};

const GlassCard = ({ children, className = "", style = {} }) => (
  <div 
    style={style}
    className={`bg-white/[0.03] backdrop-blur-xl border border-white/[0.08] rounded-2xl ${className}`}
  >
    {children}
  </div>
);

const WebcamPreview = ({ onStream, compact }) => {
  const videoRef = useRef(null);
  const [isCameraOn, setIsCameraOn] = useState(true);
  const [blocked, setBlocked] = useState(false); // permission denied, or no camera
  const live = isCameraOn && !blocked;
  useEffect(() => {
    let stream = null;
    let closed = false;
    setBlocked(false);
    if (isCameraOn) {
      navigator.mediaDevices?.getUserMedia({ video: true })
        .then(s => {
          if (closed) return s.getTracks().forEach(track => track.stop()); // left the page meanwhile
          stream = s;
          if (videoRef.current) videoRef.current.srcObject = s;
          onStream(s);
        })
        .catch(err => {
          console.error("Media error:", err);
          if (!closed) setBlocked(true);
        });
    }
    return () => {
      closed = true;
      stream?.getTracks().forEach(track => track.stop());
      onStream(null);
    };
  }, [isCameraOn]);

  return (
    <GlassCard className="relative overflow-hidden aspect-video bg-black flex items-center justify-center">
      {live ? (
        <video ref={videoRef} autoPlay muted playsInline className="w-full h-full object-cover" />
      ) : (
        <div className="flex flex-col items-center gap-3 text-slate-500">
          {!compact && <VideoOff size={32} strokeWidth={1.5} />}
          <span className={compact ? "text-[10px]" : "text-xs"}>{blocked ? "Camera blocked" : "Camera is off"}</span>
        </div>
      )}
      <div className={`absolute ${compact ? "top-1 left-1" : "top-3 left-3"} flex items-center gap-2 bg-black/40 backdrop-blur-md px-2.5 py-1 rounded-full border border-white/10`}>
        <motion.div
          animate={{ opacity: live ? [1, 0.5, 1] : 0.2 }}
          transition={{ duration: 1.5, repeat: Infinity }}
          className={`w-1.5 h-1.5 rounded-full ${live ? 'bg-red-500' : 'bg-slate-500'}`}
        />
        <span className="text-[9px] font-bold uppercase tracking-wider text-white">
          {live ? 'Live' : 'Off'}
        </span>
      </div>
      <div className={`absolute ${compact ? "bottom-1 right-1" : "bottom-3 left-1/2 -translate-x-1/2"}`}>
        <button
          onClick={() => setIsCameraOn(!isCameraOn)}
          aria-label={isCameraOn ? "Turn camera off" : "Turn camera on"}
          className={`p-2 rounded-full transition-all ${isCameraOn ? 'bg-white/10 hover:bg-white/20' : 'bg-red-500/20 text-red-400'}`}
        >
          {isCameraOn ? <Video size={16} /> : <VideoOff size={16} />}
        </button>
      </div>
    </GlassCard>
  );
};

const AnalysisDisplay = ({ analysis }) => {
  const lines = analysis.split("\n");
  const scoreAt = lines.findIndex(line => /score\W*\d+/i.test(line));
  return (
    <div className="space-y-2">
      {scoreAt >= 0 && (
        <div className="text-xl font-bold text-emerald-400 bg-emerald-500/10 border border-emerald-500/20 px-3 py-1 rounded-lg inline-block">
          {lines[scoreAt].replace(/[*#]/g, "")}
        </div>
      )}
      <div className="text-[11px] text-slate-300 leading-relaxed">
        <Reply>{lines.filter((_, i) => i !== scoreAt).join("\n")}</Reply>
      </div>
    </div>
  );
};

const RECORD_LIMIT_MS = 2 * 60 * 1000;

// Rough words on screen while speaking, from the browser's own recognizer (none in Firefox).
// Whisper's text replaces it afterwards. Phones often can't record and recognize at once, so skip them.
const startLiveText = (onText) => {
  const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!Recognition || /Android|iPhone|iPad|Mobile/i.test(navigator.userAgent)) return () => {};
  let recognition;
  let earlier = "";
  let stopped = false;
  const listen = () => {
    let heard = "";
    let failed = false;
    recognition = new Recognition();
    recognition.continuous = true;
    recognition.interimResults = true;
    recognition.lang = "en-IN";
    recognition.onresult = (event) => {
      heard = Array.from(event.results, result => result[0].transcript.trim()).join(" ");
      onText(`${earlier} ${heard}`.trim());
    };
    recognition.onerror = (event) => { failed = event.error !== "no-speech"; };
    recognition.onend = () => { // browsers stop after a pause
      earlier = `${earlier} ${heard}`.trim();
      if (!stopped && !failed) listen();
    };
    try { recognition.start(); } catch { /* live text is optional */ }
  };
  listen();
  return () => {
    stopped = true;
    if (recognition) recognition.onresult = null;
    recognition?.abort();
  };
};

const post = async (path, body, headers = {}) => {
  let res;
  try {
    res = await fetch(`${API}${path}`, {
      method: "POST",
      headers: { ...headers, Authorization: `Bearer ${localStorage.getItem("token")}` },
      body,
    });
  } catch {
    throw new Error("Could not reach the server. Check your connection and try again.");
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Something went wrong. Please try again.");
  return data;
};

const Results = ({ history, overall, average, onRestart }) => (
  <div className="flex-1 min-h-0 overflow-y-auto custom-dark-scrollbar">
    <div className="max-w-3xl mx-auto space-y-4">
      <GlassCard className="p-5 flex items-center justify-between gap-4">
        <div>
          <p className="text-xs text-slate-400">Interview complete. Your average score:</p>
          <p className="text-3xl font-bold text-emerald-400">{average}/100</p>
        </div>
        <button type="button" onClick={onRestart} className="inline-flex items-center gap-2 px-4 py-2 bg-emerald-500 hover:bg-emerald-400 text-white text-xs font-bold rounded-lg">
          <RotateCcw size={14} /> Start again
        </button>
      </GlassCard>

      <GlassCard className="p-5 text-xs text-slate-300 leading-relaxed">
        <h2 className="text-sm font-bold text-white mb-2">Overall feedback</h2>
        {overall ? <Reply>{overall}</Reply> : "No overall summary this time. See the feedback for each question below."}
      </GlassCard>

      {history.map((item, i) => (
        <GlassCard key={i} className="p-4">
          <details>
            <summary className="cursor-pointer text-xs font-bold text-white">
              Question {i + 1}: {item.score}/100
            </summary>
            <div className="mt-3 space-y-3 text-xs text-slate-300 leading-relaxed">
              <Reply>{item.question}</Reply>
              <div className="bg-white/[0.04] rounded-lg p-3">
                <p className="text-[10px] uppercase tracking-widest text-slate-500 mb-1">Your answer</p>
                <p className="whitespace-pre-wrap">{item.answer}</p>
              </div>
              <AnalysisDisplay analysis={item.analysis} />
              {item.video && <Reply>{item.video}</Reply>}
            </div>
          </details>
        </GlassCard>
      ))}
    </div>
  </div>
);

export default function InterviewSimulator() {
  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [isStarting, setIsStarting] = useState(false);
  const [answer, setAnswer] = useState("");
  const [targetJob, setTargetJob] = useState("");
  const [sessionId, setSessionId] = useState(null);
  const [question, setQuestion] = useState("");
  const [questionNumber, setQuestionNumber] = useState(0);
  const [analysis, setAnalysis] = useState(null);
  const [videoFeedback, setVideoFeedback] = useState(null);
  const [showNextButton, setShowNextButton] = useState(false);
  const [nextQuestion, setNextQuestion] = useState("");
  const [difficulty, setDifficulty] = useState("");
  const [nextDifficulty, setNextDifficulty] = useState("");
  const [nextQuestionNumber, setNextQuestionNumber] = useState(null);
  const [interviewFinished, setInterviewFinished] = useState(false);
  
  const [history, setHistory] = useState([]); // one entry per answered question
  const [overall, setOverall] = useState("");
  const [error, setError] = useState("");
  const [isRecording, setIsRecording] = useState(false);
  const [isTranscribing, setIsTranscribing] = useState(false);
  const [cameraStream, setCameraStream] = useState(null);

  const [liveText, setLiveText] = useState("");
  const [coding, setCoding] = useState(false); // split screen with the editor
  const [nextCoding, setNextCoding] = useState(false);
  const [codeState, setCodeState] = useState(NEW_CODE);

  const videoRef = useRef(null); // { recorder, chunks } for the current question
  const micRef = useRef(null);
  const micStarting = useRef(false);

  // film only while a question is waiting for its answer
  useEffect(() => {
    if (!cameraStream || !question || analysis) return;
    const chunks = [];
    const recorder = new MediaRecorder(cameraStream, { videoBitsPerSecond: 250000 });
    recorder.ondataavailable = (event) => event.data.size > 0 && chunks.push(event.data);
    recorder.start();
    videoRef.current = { recorder, chunks };
    return () => {
      if (recorder.state !== "inactive") recorder.stop();
      videoRef.current = null; // camera turned off: that footage isn't sent
    };
  }, [cameraStream, question, analysis]);

  // leaving the page throws away an unfinished voice recording
  useEffect(() => () => {
    const recorder = micRef.current;
    micRef.current = null;
    if (recorder?.state === "recording") recorder.stop();
  }, []);

  const stopVideo = async () => {
    const video = videoRef.current;
    if (!video) return null;
    if (video.recorder.state === "recording") {
      await new Promise(resolve => {
        video.recorder.onstop = resolve;
        video.recorder.stop();
      });
    }
    return video.chunks.length ? new Blob(video.chunks, { type: video.recorder.mimeType }) : null;
  };

  const toggleRecording = async () => {
    if (micRef.current?.state === "recording") {
      micRef.current.stop();
      return;
    }
    if (micStarting.current) return;
    micStarting.current = true;
    setError("");
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const recorder = new MediaRecorder(stream);
      const chunks = [];
      const timer = setTimeout(() => recorder.state === "recording" && recorder.stop(), RECORD_LIMIT_MS);
      let heard = "";
      let stopLiveText = () => {};
      recorder.ondataavailable = (event) => chunks.push(event.data);
      recorder.onstop = async () => {
        clearTimeout(timer);
        stream.getTracks().forEach(track => track.stop());
        stopLiveText();
        if (micRef.current !== recorder) return;
        setIsRecording(false);
        setIsTranscribing(true);
        try {
          const formData = new FormData();
          formData.append("audio", new Blob(chunks, { type: recorder.mimeType }), "answer");
          const { text } = await post("/interview/transcribe", formData);
          if (text) setAnswer(prev => (prev ? `${prev} ${text}` : text));
          else setError("No speech heard. Please try again.");
        } catch (err) {
          // keep the rough words rather than losing the whole answer
          if (heard) setAnswer(prev => (prev ? `${prev} ${heard}` : heard));
          setError(heard ? `${err.message} The live text was kept, so check it before submitting.` : err.message);
        }
        setLiveText("");
        setIsTranscribing(false);
      };
      micRef.current = recorder;
      recorder.start();
      setIsRecording(true);
      stopLiveText = startLiveText((text) => {
        heard = text;
        setLiveText(text);
      });
    } catch (err) {
      console.error("Mic error:", err);
      setError("Microphone is not available. Allow it in your browser, or type your answer.");
    } finally {
      micStarting.current = false;
    }
  };

  const startInterview = async () => {
    if (!targetJob.trim() || isStarting) return;
    setIsStarting(true);
    setError("");
    try {
      const data = await post("/interview/start", JSON.stringify({ role: targetJob, difficulty: "Medium" }),
        { "Content-Type": "application/json" });
      setSessionId(data.session_id);
      setQuestion(data.question);
      setCoding(!!data.coding);
      setDifficulty(data.difficulty);
      setQuestionNumber(data.question_number);
    } catch (err) {
      setError(err.message);
    } finally {
      setIsStarting(false);
    }
  };

  const code = codeOf(codeState);
  const hasCode = !!code.trim() && code !== LANGUAGES[codeState.language].template;
  const fullAnswer = () => {
    if (!hasCode) return answer;
    const output = codeState.lastRun?.code === code ? `\n\nOutput when run:\n${codeState.lastRun.output}` : "";
    return `${answer}\n\nCode (${LANGUAGES[codeState.language].name}):\n${code}${output}`.trim();
  };

  const submitAnswer = async () => {
    const submitted = fullAnswer();
    if (submitted.length > 12000) {
      setError("Your answer and code are too long to submit. Please shorten them.");
      return;
    }
    setIsAnalyzing(true);
    setError("");
    try {
      const videoBlob = await stopVideo();
      const formData = new FormData();
      formData.append("session_id", sessionId);
      formData.append("answer", submitted);
      if (videoBlob) formData.append("video", videoBlob, "recording");

      const data = await post("/interview/submit", formData);
      setAnalysis(data.analysis);
      setHistory(prev => [...prev, { question, answer: submitted, score: data.score, analysis: data.analysis, video: data.video_feedback }]);
      setOverall(data.overall || "");
      setVideoFeedback(data.video_feedback);
      setNextQuestion(data.next_question);
      setNextCoding(!!data.next_coding);
      setNextQuestionNumber(data.question_number);
      setNextDifficulty(data.difficulty);
      setShowNextButton(true);
    } catch (err) {
      setError(err.message); // the typed answer stays, so it can be submitted again
    }
    setIsAnalyzing(false);
  };

  const goToNextQuestion = () => {
    if (!nextQuestion) {
      setInterviewFinished(true);
      return;
    }
    videoRef.current = null;
    setQuestion(nextQuestion);
    setCoding(nextCoding);
    setQuestionNumber(nextQuestionNumber);
    setDifficulty(nextDifficulty);
    setAnswer("");
    setCodeState(current => ({ ...NEW_CODE, language: current.language }));
    setAnalysis(null);
    setVideoFeedback(null);
    setShowNextButton(false);
  };

  const restart = () => {
    videoRef.current = null;
    setSessionId(null);
    setQuestion("");
    setQuestionNumber(0);
    setAnswer("");
    setAnalysis(null);
    setVideoFeedback(null);
    setShowNextButton(false);
    setInterviewFinished(false);
    setHistory([]);
    setCoding(false);
    setCodeState(NEW_CODE);
    setOverall("");
    setError("");
  };

  const average = history.length ? Math.round(history.reduce((sum, item) => sum + item.score, 0) / history.length) : 0;

  const handleJobKeyPress = (e) => {
    if (e.key === 'Enter') startInterview();
  };

  return (
    <div className="flex h-screen bg-[#050b14] text-slate-200 font-sans overflow-hidden">
      <style>{`
        .custom-dark-scrollbar::-webkit-scrollbar { width: 4px; }
        .custom-dark-scrollbar::-webkit-scrollbar-track { background: transparent; }
        .custom-dark-scrollbar::-webkit-scrollbar-thumb { background: rgba(255, 255, 255, 0.1); border-radius: 10px; }
        .custom-dark-scrollbar::-webkit-scrollbar-thumb:hover { background: rgba(255, 255, 255, 0.2); }
      `}</style>
      
      <Sidebar />

      <main style={{ marginLeft: "var(--sidebar-width)" }} className="flex-1 flex flex-col min-w-0">
        <div className="p-6 flex-1 flex flex-col min-h-0">
          <div className="mb-6">
            <h1 className="text-2xl font-semibold tracking-tight text-white">AI Interview Simulator</h1>
            <p className="text-slate-400 text-xs">Real-time technical assessment environment.</p>
            {error && (
              <div role="alert" className="mt-3 flex items-center gap-3 text-xs text-red-300 bg-red-500/10 border border-red-500/20 rounded-lg px-3 py-2">
                <span className="flex-1">{error}</span>
                {sessionId && <button type="button" onClick={restart} className="underline">Start again</button>}
              </div>
            )}
          </div>

          {interviewFinished ? (
            <Results history={history} overall={overall} average={average} onRestart={restart} />
          ) : (
          <motion.div
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            className="grid grid-cols-12 gap-5 flex-1 min-h-0"
          >
            <div className={coding ? "fixed top-3 right-6 w-32 z-20" : "col-span-4 flex flex-col gap-5 min-h-0"}>
              <WebcamPreview onStream={setCameraStream} compact={coding} />
              <GlassCard className={`flex-1 flex-col min-h-0 overflow-hidden ${coding ? "hidden" : "flex"}`}>
                <div className="p-4 border-b border-white/5 flex items-center gap-2 text-slate-300 font-medium text-xs">
                  <Lightbulb size={14} className="text-amber-400" />
                  AI Coaching
                </div>
                <div className="flex-1 overflow-y-auto p-4 custom-dark-scrollbar">
                  <div className="text-[11px] text-slate-400 leading-relaxed">
                    {videoFeedback
                      ? <Reply>{videoFeedback}</Reply>
                      : analysis ? "No video for this answer, so no body language feedback."
                      : "Keep your camera on to get body language feedback after you submit."}
                  </div>
                </div>
              </GlassCard>
            </div>

            <div className="col-span-4 flex flex-col gap-5 min-h-0">
              <GlassCard style={{ minHeight: '160px' }} className={`p-5 relative flex flex-col overflow-y-auto custom-dark-scrollbar ${coding ? "flex-1" : "justify-center max-h-[60%]"}`}>
                {question ? (
                  <>
                    <div className="absolute top-5 right-5">
                      <Badge variant={difficulty === "Easy" ? "success" : difficulty === "Medium" ? "warning" : "default"}>
                        {difficulty}
                      </Badge>
                    </div>
                    <span className="text-emerald-400 font-mono text-[9px] uppercase tracking-[0.2em] mb-1.5 block">Question {questionNumber}/05</span>
                    <div role="heading" aria-level={2} className="text-sm font-medium text-white leading-snug pr-14">
                      <Reply>{question}</Reply>
                    </div>
                  </>
                ) : (
                  <div className="text-center space-y-2">
                    <Sparkles size={20} className={`mx-auto text-slate-600 ${isStarting ? 'animate-pulse text-emerald-500' : ''}`} />
                    <p className="text-xs text-slate-500">{isStarting ? "Generating Question..." : "Enter a job title to begin"}</p>
                  </div>
                )}
              </GlassCard>

              <GlassCard className={`p-4 shrink-0 ${coding ? "hidden" : ""}`}>
                <div className="flex items-center gap-2 mb-3 text-slate-300 font-medium text-xs">
                  <Briefcase size={14} className="text-slate-400" />
                  Target Job
                </div>
                <div className="relative">
                  <input 
                    type="text"
                    value={targetJob}
                    onChange={(e) => setTargetJob(e.target.value)}
                    onKeyPress={handleJobKeyPress}
                    disabled={!!sessionId}
                    placeholder="e.g. Frontend Engineer"
                    className="w-full bg-white/[0.03] border border-white/10 rounded-lg pl-3 pr-10 py-2 text-xs text-slate-300 focus:outline-none focus:border-emerald-500/40 disabled:opacity-50"
                  />
                  {!sessionId && (
                    <button 
                      onClick={startInterview}
                      aria-label="Start interview"
                      className="absolute right-2 top-1/2 -translate-y-1/2 text-slate-500 hover:text-emerald-400 transition-colors"
                    >
                      <Search size={14} />
                    </button>
                  )}
                </div>
              </GlassCard>
            </div>

            <div className={`${coding ? "col-span-8" : "col-span-4"} flex flex-col gap-5 min-h-0`}>
              <GlassCard className="flex-1 flex flex-col min-h-0 overflow-hidden">
                <div className="px-4 py-2 border-b border-white/5 bg-white/[0.02] flex items-center justify-between gap-2">
                  <span className="text-xs font-medium text-slate-300">{coding ? "Code editor" : "Your answer"}</span>
                  {question && <button type="button" onClick={() => setCoding(!coding)} className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-emerald-500/40 bg-emerald-500/10 hover:bg-emerald-500/20 text-emerald-300 text-xs font-bold">
                    <Code2 size={14} /> {coding ? "Hide editor" : "Open code editor"}
                  </button>}
                </div>
                {coding && (
                  <div className="flex-1 min-h-0 overflow-y-auto custom-dark-scrollbar border-b border-white/5 p-3">
                    <Suspense fallback={<p className="text-xs text-slate-500">Loading editor...</p>}>
                      <CodeRunner key={questionNumber} value={codeState} onChange={setCodeState} height="45vh" sessionId={sessionId} />
                    </Suspense>
                  </div>
                )}
                <div className={`border-b border-white/5 ${coding ? "h-20 shrink-0" : "flex-1 overflow-y-auto custom-dark-scrollbar"}`}>
                  <textarea
                    value={liveText ? `${answer} ${liveText}`.trim() : answer}
                    readOnly={!!liveText}
                    onChange={(e) => setAnswer(e.target.value)}
                    placeholder={coding ? "Explain your approach (type it, or click Record answer)..." : "Type your answer, or click Record answer and speak..."}
                    aria-label="Your answer"
                    className={`w-full h-full ${coding ? "" : "min-h-[150px]"} bg-transparent p-4 outline-none resize-none text-[13px] leading-relaxed text-slate-300 placeholder:text-slate-600`}
                  />
                </div>
                <div className={`h-1/3 shrink-0 overflow-y-auto custom-dark-scrollbar p-4 bg-black/10 ${coding && !analysis ? "hidden" : ""}`}>
                  {analysis ? <AnalysisDisplay analysis={analysis} /> : <div className="text-[10px] text-slate-500 italic">Analysis will appear here.</div>}
                  {coding && videoFeedback && <div className="mt-3 text-[11px] text-slate-400"><Reply>{videoFeedback}</Reply></div>}
                </div>
                <div className={`p-3 border-t border-white/5 gap-2 ${coding ? "grid grid-cols-2" : "flex flex-col"}`}>
                  {sessionId && !showNextButton && !isAnalyzing && (
                    <button type="button" onClick={toggleRecording} disabled={isTranscribing} className={`w-full py-2.5 text-xs font-bold rounded-lg flex items-center justify-center gap-2 border disabled:opacity-50 ${isRecording ? 'bg-red-500/20 text-red-300 border-red-500/30' : 'bg-white/5 text-slate-200 border-white/10 hover:bg-white/10'}`}>
                      {isRecording ? <><Square size={14} /> Stop recording</> : <><Mic size={14} /> {isTranscribing ? "Converting to text..." : "Record answer"}</>}
                    </button>
                  )}
                  {isAnalyzing ? (
                    <div className="flex items-center justify-center gap-2 p-2.5 bg-emerald-500/10 rounded-lg border border-emerald-500/20">
                      <Sparkles size={14} className="text-emerald-400 animate-spin" />
                      <span className="text-[11px] font-medium text-emerald-400">Analyzing...</span>
                    </div>
                  ) : showNextButton ? (
                      <button onClick={goToNextQuestion} className="w-full py-2.5 bg-emerald-500 text-white text-xs font-bold rounded-lg hover:bg-emerald-400 flex items-center justify-center gap-2 transition-all">
                        {nextQuestion ? "Next Question" : "See results"} <ChevronRight size={14} />
                      </button>
                  ) : (
                    <button onClick={submitAnswer} disabled={!sessionId || !(answer.trim() || hasCode) || isRecording || isTranscribing} className="w-full py-2.5 bg-white text-black text-xs font-bold rounded-lg hover:bg-slate-200 flex items-center justify-center gap-2 disabled:opacity-50 transition-all">
                      Submit Answer <ChevronRight size={14} />
                    </button>
                  )}
                </div>
              </GlassCard>
            </div>
          </motion.div>
          )}
        </div>
      </main>
    </div>
  );
}