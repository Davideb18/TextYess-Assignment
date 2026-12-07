import { BookOpen, Eye, Mail, MessageSquarePlus, Palette, X } from "lucide-react";
import type { EmailBlock, EmailEnvelope } from "../../types/models";

export type ReasoningSelection =
  | { kind: "envelope" }
  | { kind: "block"; blockId: string }
  | null;

interface ReasoningCardProps {
  selection: ReasoningSelection;
  envelope: EmailEnvelope | null;
  blocks: EmailBlock[];
  onEditInChat: (target: { blockId: string; label: string }) => void;
  onClose: () => void;
}

export function ReasoningCard({
  selection,
  envelope,
  blocks,
  onEditInChat,
  onClose,
}: ReasoningCardProps) {
  if (!selection) return null;

  if (selection.kind === "envelope" && envelope) {
    return (
      <div className="border-b border-indigo-200 bg-indigo-50/60 px-4 py-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 text-xs font-semibold text-indigo-950">
            <Mail className="h-4 w-4 text-indigo-600" />
            Why this Subject Line &amp; Preheader?
          </div>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() =>
                onEditInChat({ blockId: "__envelope__", label: "Subject Line & Preheader" })
              }
              className="inline-flex items-center gap-1 rounded-md bg-indigo-600 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-indigo-700"
            >
              <MessageSquarePlus className="h-3 w-3" />
              Edit subject in chat
            </button>
            <button
              type="button"
              onClick={onClose}
              className="rounded p-0.5 text-slate-400 hover:bg-white hover:text-slate-700"
              title="Close reasoning"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>
        <p className="mt-2 text-xs leading-relaxed text-slate-700">
          {envelope.reasoning || "Aligned subject and preheader with the campaign goal and brand voice."}
        </p>
        {envelope.design_rules_applied.length > 0 && (
          <div className="mt-2 flex flex-wrap gap-1.5">
            {envelope.design_rules_applied.map((rule, i) => (
              <span
                key={i}
                className="rounded-full border border-indigo-200 bg-white px-2 py-0.5 text-[11px] font-medium text-indigo-700"
              >
                {rule}
              </span>
            ))}
          </div>
        )}
      </div>
    );
  }

  if (selection.kind === "block") {
    const block = blocks.find((b) => b.block_id === selection.blockId);
    if (!block) return null;
    const { reasoning } = block;

    return (
      <div className="border-t border-indigo-200 bg-indigo-50/40 px-4 py-3.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <Eye className="h-4 w-4 text-indigo-600" />
            <span className="text-xs font-semibold text-indigo-950">
              Reasoning — {block.label}
            </span>
            <code className="rounded border border-indigo-200 bg-white px-1.5 py-0.5 font-mono text-[10px] text-indigo-700">
              {block.block_id}
            </code>
          </div>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() =>
                onEditInChat({ blockId: block.block_id, label: block.label })
              }
              className="inline-flex items-center gap-1 rounded-md bg-indigo-600 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-indigo-700"
              title="Attach this section to your next chat edit (you can attach multiple sections)"
            >
              <MessageSquarePlus className="h-3 w-3" />
              Add section to chat edit
            </button>
            <button
              type="button"
              onClick={onClose}
              className="rounded p-0.5 text-slate-400 hover:bg-white hover:text-slate-700"
              title="Close reasoning"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        <div className="mt-2.5 grid grid-cols-1 gap-3 md:grid-cols-2">
          <div className="rounded-lg border border-slate-200 bg-white p-2.5">
            <div className="mb-1 flex items-center gap-1.5 text-[11px] font-semibold text-slate-700">
              <Palette className="h-3.5 w-3.5 text-indigo-600" />
              Visual & Color Decisions
            </div>
            <p className="text-xs leading-relaxed text-slate-600">
              {reasoning.why_visual || "Styled with the brand's Design System palette and typography."}
            </p>
          </div>
          <div className="rounded-lg border border-slate-200 bg-white p-2.5">
            <div className="mb-1 flex items-center gap-1.5 text-[11px] font-semibold text-slate-700">
              <BookOpen className="h-3.5 w-3.5 text-indigo-600" />
              Copy, Tone & CTA Decisions
            </div>
            <p className="text-xs leading-relaxed text-slate-600">
              {reasoning.why_copy || "Written in the brand's voice and aligned with the prompt."}
            </p>
          </div>
        </div>

        {(reasoning.tokens_used.length > 0 || reasoning.brand_citations.length > 0) && (
          <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
            {reasoning.tokens_used.map((tok, i) => {
              const maybeHex = tok.match(/#[0-9a-fA-F]{6}/)?.[0];
              return (
                <span
                  key={`tok-${i}`}
                  className="inline-flex items-center gap-1.5 rounded-full border border-slate-200 bg-white px-2 py-0.5 text-[11px] text-slate-700"
                >
                  {maybeHex && (
                    <span
                      className="h-2.5 w-2.5 rounded-full border border-slate-300"
                      style={{ backgroundColor: maybeHex }}
                    />
                  )}
                  {tok}
                </span>
              );
            })}
            {reasoning.brand_citations.map((cite, i) => (
              <span
                key={`cite-${i}`}
                className="rounded-full border border-indigo-200 bg-indigo-50 px-2 py-0.5 text-[11px] text-indigo-800"
              >
                {cite}
              </span>
            ))}
          </div>
        )}
      </div>
    );
  }

  return null;
}
