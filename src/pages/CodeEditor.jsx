import React, { useState, useEffect } from 'react';
import Sidebar from '../components/sidebar';
import CodeRunner from '../components/CodeRunner';
import { LANGUAGES, NEW_CODE } from '../components/languages';

const loadSaved = () => {
  try {
    const saved = JSON.parse(localStorage.getItem("codeEditor"));
    return saved && LANGUAGES[saved.language] ? saved : NEW_CODE;
  } catch {
    return NEW_CODE;
  }
};

export default function CodeEditor() {
  const [value, setValue] = useState(loadSaved);

  // keeps your code on this browser after a refresh
  useEffect(() => {
    try { localStorage.setItem("codeEditor", JSON.stringify(value)); } catch { /* storage blocked */ }
  }, [value]);

  return (
    <div className="flex h-screen bg-[#050b14] text-slate-200 font-sans overflow-hidden">
      <Sidebar />
      <main style={{ marginLeft: "var(--sidebar-width)" }} className="flex-1 min-w-0 overflow-y-auto p-6">
        <h1 className="text-2xl font-semibold text-white">Code Editor</h1>
        <p className="text-slate-400 text-xs mb-4">Write and run code. Saved in this browser only.</p>
        <CodeRunner value={value} onChange={setValue} height="55vh" />
      </main>
    </div>
  );
}
