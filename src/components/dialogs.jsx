// The site's own popups, used instead of the browser's alert, confirm and prompt.
import React, { useEffect, useLayoutEffect, useRef, useState } from "react";
import { AlertTriangle, CheckCircle2, X } from "lucide-react";

const emit = (name, detail) => window.dispatchEvent(new CustomEvent(name, { detail }));

/** A short notice that goes away on its own. type: "error" (default) or "success" */
export const toast = (message, type = "error") => emit("app-toast", { message: String(message), type });

/** Resolves true only if the person presses the confirm button. */
export const confirmDialog = (message, confirmLabel = "Delete") =>
  new Promise((resolve) => emit("app-confirm", { message, confirmLabel, resolve }));

/** The native <dialog> gives the focus trap, the Escape key and the top layer for free. */
export function Modal({ title, onClose, children }) {
  const ref = useRef(null);
  useLayoutEffect(() => {
    const dialog = ref.current;
    dialog.showModal();
    return () => dialog.close(); // before removal, so focus goes back to where it was
  }, []);

  return (
    <dialog
      ref={ref}
      aria-label={title}
      onCancel={(e) => { e.preventDefault(); onClose(); }}
      onClose={() => { if (ref.current && !ref.current.open) onClose(); }}
      className="m-auto w-[calc(100%-2rem)] max-w-sm rounded-2xl border border-white/10 bg-[#0f172a] p-6 text-slate-200 shadow-2xl backdrop:bg-black/70 backdrop:backdrop-blur-sm"
    >
      <h2 className="text-lg font-bold text-white mb-4">{title}</h2>
      {children}
    </dialog>
  );
}

export function DialogHost() {
  const [toasts, setToasts] = useState([]);
  const [question, setQuestion] = useState(null);
  const pending = useRef(null);

  useEffect(() => {
    let nextId = 0;
    const addToast = ({ detail }) => {
      const id = ++nextId;
      setToasts((list) => [...list.filter((t) => t.message !== detail.message), { ...detail, id }]);
      setTimeout(() => setToasts((list) => list.filter((t) => t.id !== id)), 5000);
    };
    const ask = ({ detail }) => {
      pending.current?.resolve(false);
      pending.current = detail;
      setQuestion(detail);
    };
    window.addEventListener("app-toast", addToast);
    window.addEventListener("app-confirm", ask);
    return () => {
      window.removeEventListener("app-toast", addToast);
      window.removeEventListener("app-confirm", ask);
    };
  }, []);

  const answer = (yes) => {
    pending.current?.resolve(yes);
    pending.current = null;
    setQuestion(null);
  };

  return (
    <>
      <div aria-live="polite" className="fixed top-4 right-4 z-[100] flex w-[calc(100%-2rem)] max-w-sm flex-col gap-2 pointer-events-none">
        {toasts.map((t) => (
          <div
            key={t.id}
            className={`pointer-events-auto flex items-start gap-3 rounded-xl border bg-[#0f172a] px-4 py-3 text-sm text-slate-200 shadow-2xl ${t.type === "success" ? "border-emerald-500/40" : "border-red-500/40"}`}
          >
            {t.type === "success"
              ? <CheckCircle2 size={18} className="shrink-0 text-emerald-400" />
              : <AlertTriangle size={18} className="shrink-0 text-red-400" />}
            <p className="flex-1">{t.message}</p>
            <button onClick={() => setToasts((list) => list.filter((x) => x.id !== t.id))} aria-label="Dismiss" className="text-slate-500 hover:text-white">
              <X size={16} />
            </button>
          </div>
        ))}
      </div>

      {question && (
        <Modal title={question.message} onClose={() => answer(false)}>
          <div className="flex gap-3 pt-2">
            <button onClick={() => answer(false)} className="flex-1 py-2.5 rounded-xl border border-white/10 bg-white/5 hover:bg-white/10 text-sm font-semibold">
              Cancel
            </button>
            <button onClick={() => answer(true)} className="flex-1 py-2.5 rounded-xl bg-red-600 hover:bg-red-500 text-sm font-bold text-white">
              {question.confirmLabel}
            </button>
          </div>
        </Modal>
      )}
    </>
  );
}
