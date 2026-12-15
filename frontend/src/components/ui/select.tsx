import { useId } from 'react';
import { Select as SelectPrimitive } from 'radix-ui';
import { Check, ChevronDown, ChevronUp } from 'lucide-react';

export type SelectOption = { value: string; label: string; disabled?: boolean; selected?: boolean };
const EMPTY_VALUE = '__empty_selection__';

export function Select({label, value, onValueChange, options, placeholder = 'Select an option', disabled = false, hideCheck = false, displayValue}: {
  label: string;
  value: string;
  onValueChange: (value: string) => void;
  options: SelectOption[];
  placeholder?: string;
  disabled?: boolean;
  hideCheck?: boolean;
  displayValue?: string;
}) {
  const id = useId();
  return <SelectPrimitive.Root value={value || EMPTY_VALUE} onValueChange={next => onValueChange(next === EMPTY_VALUE ? '' : next)} disabled={disabled}>
    <SelectPrimitive.Trigger id={id} aria-label={label} data-slot="select-trigger" className="select-trigger">
      {displayValue !== undefined ? <span className="truncate">{displayValue}</span> : <SelectPrimitive.Value placeholder={placeholder}/>}<SelectPrimitive.Icon asChild><ChevronDown size={16}/></SelectPrimitive.Icon>
    </SelectPrimitive.Trigger>
    <SelectPrimitive.Portal><SelectPrimitive.Content data-slot="select-content" className="select-content" position="popper" sideOffset={6} collisionPadding={12}>
      <SelectPrimitive.ScrollUpButton className="select-scroll"><ChevronUp size={16}/></SelectPrimitive.ScrollUpButton>
      <SelectPrimitive.Viewport className="select-viewport">{options.map(option => <SelectPrimitive.Item data-slot="select-item" data-selected={option.selected ? 'true' : undefined} className={`select-item${hideCheck ? ' no-check' : ''}`} key={option.value} value={option.value || EMPTY_VALUE} disabled={option.disabled}>
        <SelectPrimitive.ItemText>{option.label}</SelectPrimitive.ItemText>{!hideCheck && <SelectPrimitive.ItemIndicator className="select-check"><Check size={15}/></SelectPrimitive.ItemIndicator>}
      </SelectPrimitive.Item>)}</SelectPrimitive.Viewport>
      <SelectPrimitive.ScrollDownButton className="select-scroll"><ChevronDown size={16}/></SelectPrimitive.ScrollDownButton>
    </SelectPrimitive.Content></SelectPrimitive.Portal>
  </SelectPrimitive.Root>;
}
