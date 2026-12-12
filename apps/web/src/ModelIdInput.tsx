import { useEffect, useId, useState, type RefObject } from 'react';
import { Icon } from './Icon';
import type { ModelMetadata } from '../../../packages/contracts/compatible-model.ts';

export function ModelIdInput({
  lang,
  value,
  onChange,
  suggestions,
  metadata,
  inputRef,
  hintId,
  invalid,
  maxLength,
}: {
  lang: string;
  value: string;
  onChange: (value: string) => void;
  suggestions: string[];
  metadata: Record<string, ModelMetadata>;
  inputRef: RefObject<HTMLInputElement | null>;
  hintId: string;
  invalid: boolean;
  maxLength: number;
}) {
  const id = useId();
  const listId = `${id}-options`;
  const [open, setOpen] = useState(false);
  const [filtering, setFiltering] = useState(false);
  const [activeModel, setActiveModel] = useState('');
  const query = filtering ? value.trim().toLowerCase() : '';
  const options = query
    ? suggestions.filter(
        (model) =>
          model.toLowerCase().includes(query) ||
          (Object.hasOwn(metadata, model) && metadata[model].label.toLowerCase().includes(query)),
      )
    : suggestions;
  const expanded = open && options.length > 0;
  const active = options.indexOf(activeModel);
  const activeId = expanded && active >= 0 ? `${listId}-${active}` : undefined;

  useEffect(() => {
    if (activeId) document.getElementById(activeId)?.scrollIntoView({ block: 'nearest' });
  }, [activeId]);

  function browse(show: boolean) {
    setOpen(show);
    setFiltering(false);
    setActiveModel('');
  }

  function select(model: string) {
    onChange(model);
    browse(false);
  }

  const label = lang === 'vi' ? 'Mã model' : 'Model ID';
  const number = new Intl.NumberFormat(lang);
  return (
    <div className="settings-field model-picker">
      <label id={`${id}-label`} htmlFor={id}>
        {label}
      </label>
      <div className="model-picker-control">
        <input
          ref={inputRef}
          id={id}
          role="combobox"
          value={value}
          maxLength={maxLength}
          autoComplete="off"
          placeholder={suggestions[0]}
          aria-autocomplete="list"
          aria-expanded={expanded}
          aria-controls={listId}
          aria-activedescendant={activeId}
          aria-describedby={hintId}
          aria-invalid={invalid}
          required
          onClick={() => {
            if (!open) browse(true);
          }}
          onBlur={() => browse(false)}
          onChange={(event) => {
            onChange(event.target.value);
            setOpen(true);
            setFiltering(true);
            setActiveModel('');
          }}
          onKeyDown={(event) => {
            if (event.nativeEvent.isComposing) return;
            if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
              if (!options.length) return;
              event.preventDefault();
              setOpen(true);
              const direction = event.key === 'ArrowDown' ? 1 : -1;
              const start = activeId ? active : direction > 0 ? -1 : 0;
              setActiveModel(options[(start + direction + options.length) % options.length]);
            } else if (event.key === 'Enter' && activeId) {
              event.preventDefault();
              select(activeModel);
            } else if (event.key === 'Escape' && open) {
              event.preventDefault();
              event.stopPropagation();
              browse(false);
            }
          }}
        />
        {suggestions.length > 0 && (
          <button
            type="button"
            tabIndex={-1}
            aria-label={lang === 'vi' ? 'Gợi ý model' : 'Model suggestions'}
            aria-controls={listId}
            aria-expanded={expanded}
            onMouseDown={(event) => event.preventDefault()}
            onClick={() => {
              inputRef.current?.focus();
              browse(!expanded);
            }}
          >
            <Icon name="chevron-down" size={16} />
          </button>
        )}
        <ul id={listId} role="listbox" aria-labelledby={`${id}-label`} hidden={!expanded}>
          {expanded &&
            options.map((model, index) => {
              const info = Object.hasOwn(metadata, model) ? metadata[model] : undefined;
              const details = [
                info?.label,
                info?.context &&
                  (lang === 'vi'
                    ? `Ngữ cảnh tối đa ${number.format(info.context)} token`
                    : `Up to ${number.format(info.context)} context tokens`),
                info?.vision && (lang === 'vi' ? 'Nhận ảnh' : 'Vision'),
                info?.tools && (lang === 'vi' ? 'Gọi công cụ' : 'Tool calling'),
              ].filter(Boolean);
              return (
                <li
                  key={model}
                  id={`${listId}-${index}`}
                  role="option"
                  aria-selected={index === active}
                  onMouseDown={(event) => event.preventDefault()}
                  onClick={() => select(model)}
                >
                  {model}
                  {details.length > 0 && <small>{details.join(' · ')}</small>}
                </li>
              );
            })}
        </ul>
      </div>
    </div>
  );
}
