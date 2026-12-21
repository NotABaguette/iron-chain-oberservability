// «تغییر رمز» from the user menu: current, new and repeat; POST /api/me/password.
import { useState, type ChangeEvent } from 'react';
import { useMutation } from '@tanstack/react-query';
import { ApiError, changePassword, isMissingRoute } from '../api/client';
import { faText } from '../fa';
import { Dialog } from './Dialog';
import { ServerUpdateNote } from './Provenance';
import { errorText } from './States';

const MIN_PASSWORD = 8;

export function passwordError(e: unknown): string {
  if (e instanceof ApiError) {
    if (e.status === 403) return 'رمز فعلی درست نیست.';
    // A Persian detail from the server is shown as is; FastAPI's own validation answer is not.
    if (e.status === 422) return /[\u0600-\u06FF]/.test(e.message) ? faText(e.message) : 'رمز تازه باید دست‌کم ۸ نویسه باشد.';
    if (e.status === 429) return 'تلاش‌های زیادی انجام شد؛ چند دقیقه بعد دوباره امتحان کنید.';
  }
  return faText(errorText(e));
}

export function PasswordDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [f, setF] = useState({ current: '', next: '', repeat: '' });
  const [shown, setShown] = useState(false);
  const m = useMutation({ mutationFn: () => changePassword({ current: f.current, new: f.next }) });
  const close = () => {
    setF({ current: '', next: '', repeat: '' });
    setShown(false);
    m.reset();
    onClose();
  };
  const short = f.next !== '' && f.next.length < MIN_PASSWORD;
  const mismatch = f.repeat !== '' && f.repeat !== f.next;
  const same = f.next !== '' && f.next === f.current;
  const ready = f.current !== '' && f.next.length >= MIN_PASSWORD && f.repeat === f.next && !same;
  const set = (k: keyof typeof f) => (e: ChangeEvent<HTMLInputElement>) => {
    setF({ ...f, [k]: e.target.value });
    if (m.isError) m.reset();
  };
  const type = shown ? 'text' : 'password';
  return (
    <Dialog
      open={open}
      title="تغییر رمز عبور"
      onClose={close}
      footer={
        m.isSuccess ? (
          <button className="btn primary" type="button" onClick={close} autoFocus>
            بستن
          </button>
        ) : (
          <>
            <button className="btn primary" type="submit" form="password-form" disabled={!ready || m.isPending}>
              {m.isPending ? 'در حال ذخیره…' : 'ذخیرهٔ رمز تازه'}
            </button>
            <button className="btn" type="button" onClick={close}>
              انصراف
            </button>
          </>
        )
      }
    >
      {m.isSuccess ? (
        <p className="form-ok" role="status">
          <span aria-hidden="true">✓ </span>رمز عبور عوض شد. از این پس با رمز تازه وارد شوید؛ نشست‌های باز دیگر شما برقرار می‌مانند.
        </p>
      ) : isMissingRoute(m.error) ? (
        <ServerUpdateNote what="تغییر رمز از وب" />
      ) : (
        <form
          id="password-form"
          className="stack-form"
          onSubmit={(e) => {
            e.preventDefault();
            if (ready) m.mutate();
          }}
        >
          <label className="field">
            <span className="field-label">رمز فعلی</span>
            <input type={type} autoComplete="current-password" required value={f.current} onChange={set('current')} data-autofocus />
          </label>
          <label className="field">
            <span className="field-label">رمز تازه (دست‌کم ۸ نویسه)</span>
            <input type={type} autoComplete="new-password" required minLength={MIN_PASSWORD} value={f.next} onChange={set('next')} aria-invalid={short || same} aria-describedby="pw-next-hint" />
            <span id="pw-next-hint" className={`small ${short || same ? 'form-error' : 'muted'}`}>
              {short ? 'کوتاه است؛ دست‌کم ۸ نویسه.' : same ? 'رمز تازه با رمز فعلی یکی است.' : 'ترکیبی از حرف و عدد که جای دیگری به کار نبرده‌اید.'}
            </span>
          </label>
          <label className="field">
            <span className="field-label">تکرار رمز تازه</span>
            <input type={type} autoComplete="new-password" required value={f.repeat} onChange={set('repeat')} aria-invalid={mismatch} aria-describedby="pw-repeat-hint" />
            <span id="pw-repeat-hint" className={`small ${mismatch ? 'form-error' : 'muted'}`} aria-live="polite">
              {mismatch ? 'با رمز تازه یکی نیست.' : '\u00a0'}
            </span>
          </label>
          <label className="check-label">
            <input type="checkbox" checked={shown} onChange={(e) => setShown(e.target.checked)} /> نمایش رمزها
          </label>
          {m.isError && (
            <p className="form-error" role="alert">
              {passwordError(m.error)}
            </p>
          )}
        </form>
      )}
    </Dialog>
  );
}
