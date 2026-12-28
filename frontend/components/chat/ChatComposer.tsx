'use client';

import { useEffect, useRef, useState } from 'react';
import { useRouter } from 'next/navigation';
import { ArrowUp, Globe, Plus, Search as Telescope, Square, Upload, X } from 'lucide-react';
import clsx from 'clsx';
import type { ChatTool } from '@/hooks/useChatStream';

const TOOLS: { id: ChatTool; label: string; description: string; icon: typeof Globe }[] = [
  { id: 'web_search', label: 'Web search', description: 'Look beyond your documents', icon: Globe },
  { id: 'deep_research', label: 'Deep research', description: 'Multi-step, thorough analysis', icon: Telescope },
];

type ChatComposerProps = {
  isStreaming: boolean;
  scopeLabel: string;
  tools: ChatTool[];
  onToolsChange: (tools: ChatTool[]) => void;
  onSubmit: (value: string) => void;
  onStop: () => void;
};

export function ChatComposer({ isStreaming, scopeLabel, tools, onToolsChange, onSubmit, onStop }: ChatComposerProps) {
  const [value, setValue] = useState('');
  const [menuOpen, setMenuOpen] = useState(false);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  const router = useRouter();

  useEffect(() => {
    if (!menuOpen) return;
    const close = (event: MouseEvent) => {
      if (!menuRef.current?.contains(event.target as Node)) setMenuOpen(false);
    };
    const onKey = (event: KeyboardEvent) => event.key === 'Escape' && setMenuOpen(false);
    document.addEventListener('mousedown', close);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', close);
      document.removeEventListener('keydown', onKey);
    };
  }, [menuOpen]);

  const resize = (element: HTMLTextAreaElement) => {
    element.style.height = 'auto';
    element.style.height = `${Math.min(element.scrollHeight, 220)}px`;
  };

  const submit = () => {
    const content = value.trim();
    if (!content || isStreaming) return;
    onSubmit(content);
    setValue('');
    if (textareaRef.current) textareaRef.current.style.height = 'auto';
  };

  const toggleTool = (tool: ChatTool) => {
    onToolsChange(tools.includes(tool) ? tools.filter((item) => item !== tool) : [...tools, tool]);
    setMenuOpen(false);
    textareaRef.current?.focus();
  };

  const placeholder = scopeLabel.toLowerCase() === 'all projects' ? 'Ask anything across your projects' : `Ask about ${scopeLabel}`;

  return (
    <div className="shrink-0 bg-background px-3 pb-3 pt-1 md:px-6 md:pb-4">
      <form
        onSubmit={(event) => {
          event.preventDefault();
          submit();
        }}
        className="mx-auto flex max-w-3xl flex-col gap-2"
      >
        <div className="flex flex-col gap-1 rounded-3xl border border-input bg-card p-2 shadow-sm transition-shadow focus-within:shadow-md focus-within:ring-1 focus-within:ring-ring/40">
          <label htmlFor="chat-input" className="sr-only">
            Message CO.GPT
          </label>
          <textarea
            id="chat-input"
            ref={textareaRef}
            value={value}
            rows={1}
            onChange={(event) => {
              setValue(event.target.value);
              resize(event.target);
            }}
            onKeyDown={(event) => {
              if (event.nativeEvent.isComposing || event.keyCode === 229) return;
              if (event.key === 'Enter' && !event.shiftKey) {
                event.preventDefault();
                submit();
              }
            }}
            placeholder={placeholder}
            className="scrollbar-thin max-h-56 resize-none bg-transparent px-3 pb-1 pt-2 text-[15px] leading-relaxed outline-none placeholder:text-muted-foreground"
          />

          <div className="flex items-center gap-1.5">
            <div ref={menuRef} className="relative">
              <button
                type="button"
                onClick={() => setMenuOpen((open) => !open)}
                aria-haspopup="menu"
                aria-expanded={menuOpen}
                aria-label="Attachments and tools"
                title="Attachments and tools"
                className="flex h-9 w-9 items-center justify-center rounded-full border border-border text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
              >
                <Plus className={clsx('h-4 w-4 transition-transform', menuOpen && 'rotate-45')} />
              </button>
              {menuOpen && (
                <div
                  role="menu"
                  className="absolute bottom-11 left-0 z-50 flex w-64 flex-col gap-0.5 rounded-2xl border border-border bg-popover p-1.5 text-popover-foreground shadow-xl"
                >
                  <button
                    type="button"
                    role="menuitem"
                    onClick={() => router.push('/documents')}
                    className="flex items-center gap-3 rounded-xl px-2.5 py-2 text-left text-sm hover:bg-muted"
                  >
                    <Upload className="h-4 w-4 text-muted-foreground" />
                    <span className="flex flex-col">
                      <span className="font-medium">Upload files</span>
                      <span className="text-xs text-muted-foreground">PDFs, docs, spreadsheets</span>
                    </span>
                  </button>
                  <div className="my-1 h-px bg-border" role="separator" />
                  {TOOLS.map((tool) => {
                    const Icon = tool.icon;
                    const active = tools.includes(tool.id);
                    return (
                      <button
                        key={tool.id}
                        type="button"
                        role="menuitemcheckbox"
                        aria-checked={active}
                        onClick={() => toggleTool(tool.id)}
                        className={clsx(
                          'flex items-center gap-3 rounded-xl px-2.5 py-2 text-left text-sm hover:bg-muted',
                          active && 'bg-primary/10',
                        )}
                      >
                        <Icon className={clsx('h-4 w-4', active ? 'text-primary' : 'text-muted-foreground')} />
                        <span className="flex flex-col">
                          <span className="font-medium">{tool.label}</span>
                          <span className="text-xs text-muted-foreground">{tool.description}</span>
                        </span>
                      </button>
                    );
                  })}
                </div>
              )}
            </div>

            {TOOLS.filter((tool) => tools.includes(tool.id)).map((tool) => {
              const Icon = tool.icon;
              return (
                <span
                  key={tool.id}
                  className="flex items-center gap-1.5 rounded-full bg-primary/10 py-1 pl-2.5 pr-1 text-xs font-medium text-primary"
                >
                  <Icon className="h-3.5 w-3.5" />
                  <span className="hidden sm:inline">{tool.label}</span>
                  <button
                    type="button"
                    onClick={() => toggleTool(tool.id)}
                    aria-label={`Turn off ${tool.label}`}
                    className="rounded-full p-0.5 hover:bg-primary/15"
                  >
                    <X className="h-3 w-3" />
                  </button>
                </span>
              );
            })}

            <div className="ml-auto">
              {isStreaming ? (
                <button
                  type="button"
                  onClick={onStop}
                  aria-label="Stop generating"
                  title="Stop generating"
                  className="flex h-9 w-9 items-center justify-center rounded-full bg-foreground text-background transition-opacity hover:opacity-90"
                >
                  <Square className="h-3.5 w-3.5" fill="currentColor" />
                </button>
              ) : (
                <button
                  type="submit"
                  disabled={!value.trim()}
                  aria-label="Send message"
                  className="flex h-9 w-9 items-center justify-center rounded-full bg-primary text-primary-foreground transition-colors hover:bg-primary/90 disabled:cursor-not-allowed disabled:bg-muted disabled:text-muted-foreground"
                >
                  <ArrowUp className="h-4 w-4" />
                </button>
              )}
            </div>
          </div>
        </div>
        <p className="text-center text-xs text-muted-foreground">
          Searching <span className="font-medium text-foreground">{scopeLabel}</span>. CO.GPT can make mistakes, so
          check the cited sources.
        </p>
      </form>
    </div>
  );
}
