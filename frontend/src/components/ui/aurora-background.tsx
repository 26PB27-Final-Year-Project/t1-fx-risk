import type { HTMLAttributes, ReactNode } from 'react';
import { cn } from '@/lib/utils';

/** A restrained, CSS-only adaptation of the aurora backdrop used on the home screen. */
export function AuroraBackground({ children, className, ...props }: HTMLAttributes<HTMLDivElement> & { children: ReactNode }) {
  return <div className={cn('aurora-background', className)} {...props}><div className="aurora-background__light" aria-hidden="true"/>{children}</div>;
}
