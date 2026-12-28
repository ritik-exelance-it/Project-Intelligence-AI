'use client';

import { useEffect, useId, useMemo, useRef, useState } from 'react';
import { Check, ChevronsUpDown, Layers, FolderOpen, Search } from 'lucide-react';
import clsx from 'clsx';
import type { Project } from '@/types/project';

type ProjectSelectorProps = {
  projects: Project[];
  value: string;
  onChange: (projectId: string) => void;
  isLoading?: boolean;
};

type Option = { id: string; name: string; description?: string };

const ALL_PROJECTS: Option = { id: '', name: 'All projects', description: 'Search across every project' };

export function ProjectSelector({ projects, value, onChange, isLoading }: ProjectSelectorProps) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const [activeIndex, setActiveIndex] = useState(0);
  const rootRef = useRef<HTMLDivElement>(null);
  const buttonRef = useRef<HTMLButtonElement>(null);
  const searchRef = useRef<HTMLInputElement>(null);
  const listId = useId();

  const options = useMemo<Option[]>(() => {
    const normalized = query.trim().toLowerCase();
    const projectOptions = projects
      .filter((project) => !normalized || project.name.toLowerCase().includes(normalized))
      .map((project) => ({ id: project.id, name: project.name, description: project.description }));
    return normalized ? projectOptions : [ALL_PROJECTS, ...projectOptions];
  }, [projects, query]);

  const selected = projects.find((project) => project.id === value);

  useEffect(() => {
    if (!open) return;
    const handlePointerDown = (event: MouseEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener('mousedown', handlePointerDown);
    searchRef.current?.focus();
    return () => document.removeEventListener('mousedown', handlePointerDown);
  }, [open]);

  const openMenu = () => {
    setQuery('');
    const index = Math.max(0, value ? projects.findIndex((project) => project.id === value) + 1 : 0);
    setActiveIndex(index);
    setOpen(true);
  };

  const choose = (option: Option) => {
    onChange(option.id);
    setOpen(false);
    buttonRef.current?.focus();
  };

  const handleKeyDown = (event: React.KeyboardEvent) => {
    if (event.key === 'Escape') {
      event.preventDefault();
      setOpen(false);
      buttonRef.current?.focus();
    } else if (event.key === 'ArrowDown') {
      event.preventDefault();
      setActiveIndex((index) => Math.min(options.length - 1, index + 1));
    } else if (event.key === 'ArrowUp') {
      event.preventDefault();
      setActiveIndex((index) => Math.max(0, index - 1));
    } else if (event.key === 'Enter' && options[activeIndex]) {
      event.preventDefault();
      choose(options[activeIndex]);
    }
  };

  return (
    <div ref={rootRef} className="relative min-w-0">
      <button
        ref={buttonRef}
        type="button"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={open ? listId : undefined}
        onClick={() => (open ? setOpen(false) : openMenu())}
        className="flex max-w-xs items-center gap-2.5 rounded-lg border border-border bg-background py-1.5 pl-2 pr-2.5 text-left transition-colors hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-muted text-primary">
          {selected ? <FolderOpen className="h-4 w-4" /> : <Layers className="h-4 w-4" />}
        </span>
        <span className="flex min-w-0 flex-col leading-tight">
          <span className="font-mono text-xs uppercase tracking-wider text-muted-foreground">Scope</span>
          <span className="truncate text-sm font-medium">
            {isLoading ? 'Loading projects' : selected?.name ?? 'All projects'}
          </span>
        </span>
        <ChevronsUpDown className="ml-1 h-4 w-4 shrink-0 text-muted-foreground" />
      </button>

      {open && (
        <div
          className="absolute left-0 top-full z-50 mt-2 w-80 max-w-[calc(100vw-2rem)] overflow-hidden rounded-lg border border-border bg-popover text-popover-foreground shadow-lg"
          onKeyDown={handleKeyDown}
        >
          <div className="flex items-center gap-2 border-b border-border px-3">
            <Search className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
            <label htmlFor={`${listId}-search`} className="sr-only">
              Filter projects
            </label>
            <input
              ref={searchRef}
              id={`${listId}-search`}
              value={query}
              onChange={(event) => {
                setQuery(event.target.value);
                setActiveIndex(0);
              }}
              placeholder="Filter projects"
              role="combobox"
              aria-expanded="true"
              aria-controls={listId}
              aria-activedescendant={options[activeIndex] ? `${listId}-${activeIndex}` : undefined}
              className="h-10 w-full bg-transparent text-sm outline-none placeholder:text-muted-foreground"
            />
          </div>
          <ul id={listId} role="listbox" aria-label="Project scope" className="max-h-72 overflow-y-auto p-1">
            {options.length === 0 ? (
              <li className="px-3 py-6 text-center text-sm text-muted-foreground">No matching projects</li>
            ) : (
              options.map((option, index) => {
                const isSelected = option.id === value;
                return (
                  <li
                    key={option.id || 'all'}
                    id={`${listId}-${index}`}
                    role="option"
                    aria-selected={isSelected}
                    onMouseEnter={() => setActiveIndex(index)}
                    onClick={() => choose(option)}
                    className={clsx(
                      'flex cursor-pointer items-start gap-3 rounded-md px-3 py-2',
                      index === activeIndex && 'bg-muted',
                    )}
                  >
                    <span className="mt-0.5 text-primary">
                      {option.id ? <FolderOpen className="h-4 w-4" /> : <Layers className="h-4 w-4" />}
                    </span>
                    <span className="flex min-w-0 flex-1 flex-col">
                      <span className="truncate text-sm font-medium">{option.name}</span>
                      {option.description && (
                        <span className="truncate text-xs text-muted-foreground">{option.description}</span>
                      )}
                    </span>
                    {isSelected && <Check className="mt-0.5 h-4 w-4 text-primary" aria-hidden="true" />}
                  </li>
                );
              })
            )}
          </ul>
        </div>
      )}
    </div>
  );
}
