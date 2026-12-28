import React, { useState, useEffect, useRef } from 'react';
import axios from 'axios';
import CodeMirror from '@uiw/react-codemirror';
import { python } from '@codemirror/lang-python';
import { javascript } from '@codemirror/lang-javascript';
import { cpp } from '@codemirror/lang-cpp';
import { java } from '@codemirror/lang-java';
import { go } from '@codemirror/lang-go';
import { rust } from '@codemirror/lang-rust';
import { php } from '@codemirror/lang-php';
import { sql } from '@codemirror/lang-sql';
import { StreamLanguage } from '@codemirror/language';
import { csharp, kotlin } from '@codemirror/legacy-modes/mode/clike';
import { swift } from '@codemirror/legacy-modes/mode/swift';
import { ruby } from '@codemirror/legacy-modes/mode/ruby';
import { Play } from 'lucide-react';
import { LANGUAGES, codeOf } from './languages';

const HIGHLIGHT = {
  python: python(), javascript: javascript(), typescript: javascript({ typescript: true }),
  c: cpp(), cpp: cpp(), java: java(), go: go(), rust: rust(), php: php(), sql: sql(),
  csharp: StreamLanguage.define(csharp), kotlin: StreamLanguage.define(kotlin),
  swift: StreamLanguage.define(swift), ruby: StreamLanguage.define(ruby),
};

// value = { language, drafts: {language: code}, lastRun: {code, output} }
export default function CodeRunner({ value, onChange, height = '320px', sessionId }) {
  const [input, setInput] = useState("");
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [running, setRunning] = useState(false);
  const { language } = value;
  const code = codeOf(value);
  const outputRef = useRef(null);

  useEffect(() => {
    if (result || error) outputRef.current?.scrollIntoView({ block: 'nearest' });
  }, [result, error]);

  const run = async () => {
    setRunning(true);
    setError("");
    setResult(null);
    try {
      const res = await axios.post(`${import.meta.env.VITE_API_BASE_URL}/code/run`, { language, code, input, session_id: sessionId || "" },
        { headers: { Authorization: `Bearer ${localStorage.getItem("token")}` } });
      setResult(res.data);
      const output = `${res.data.output || ""}${res.data.error || ""}`.slice(0, 1000);
      onChange(current => ({ ...current, lastRun: { code, output } }));
    } catch (err) {
      const detail = err.response?.data?.detail;
      setError(typeof detail === "string" ? detail : "Could not run the code. Please try again.");
    }
    setRunning(false);
  };

  return (
    <div className="space-y-2 text-xs">
      <div className="flex items-center gap-2">
        <select
          value={language}
          onChange={(e) => { setResult(null); setError(""); onChange(current => ({ ...current, language: e.target.value })); }}
          aria-label="Programming language"
          className="bg-[#0b1220] border border-white/10 rounded-lg px-2 py-1.5 text-slate-200"
        >
          {Object.entries(LANGUAGES).map(([key, { name }]) => <option key={key} value={key}>{name}</option>)}
        </select>
        <button type="button" onClick={run} disabled={running || !code.trim()} className="ml-auto inline-flex items-center gap-1 px-4 py-1.5 bg-emerald-500 hover:bg-emerald-400 text-white font-bold rounded-lg disabled:opacity-50">
          <Play size={12} /> {running ? "Running..." : "Run"}
        </button>
      </div>

      <div className="border border-white/10 rounded-lg overflow-hidden text-[13px]">
        <CodeMirror
          value={code}
          height={height}
          theme="dark"
          extensions={[HIGHLIGHT[language]]}
          aria-label="Code editor"
          onChange={(next) => onChange(current => ({ ...current, drafts: { ...current.drafts, [current.language]: next } }))}
        />
      </div>

      <textarea
        value={input}
        onChange={(e) => setInput(e.target.value)}
        placeholder="Input for your program (type it all before running)"
        aria-label="Program input"
        rows={2}
        className="w-full bg-white/[0.03] border border-white/10 rounded-lg p-2 font-mono text-slate-300 outline-none"
      />

      <div aria-live="polite" ref={outputRef}>
        {error && <p className="text-red-300">{error}</p>}
        {result && (
          <pre className="max-h-48 overflow-auto whitespace-pre-wrap bg-black/40 rounded-lg p-3 font-mono text-slate-200">
            {result.output}
            {result.error && <span className="text-red-300">{result.error}</span>}
            {!result.output && !result.error && "(no output)"}
            <span className="block mt-2 text-slate-500">
              {result.exit_code === 124 ? "Time limit reached" : `Exit code ${result.exit_code}`}
              {result.time ? ` · ${result.time}s` : ""}{result.truncated ? " · output cut" : ""}
            </span>
          </pre>
        )}
      </div>
    </div>
  );
}
