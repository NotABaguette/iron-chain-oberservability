import { useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { login, USE_MOCK } from '../api/client';
import { errorText } from '../components/States';

export default function Login() {
  const qc = useQueryClient();
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const m = useMutation({
    mutationFn: login,
    onSuccess: (me) => {
      qc.setQueryData(['me'], me);
      qc.removeQueries({ predicate: (q) => q.queryKey[0] !== 'me' });
    },
  });
  return (
    <div className="login-wrap">
      <form
        className="login"
        onSubmit={(e) => {
          e.preventDefault();
          m.mutate({ username, password });
        }}
      >
        <h1>ورود به پایش زنجیره فولاد</h1>
        <div className="field">
          <label className="field-label" htmlFor="u">
            نام کاربری
          </label>
          <input id="u" autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} required autoFocus />
        </div>
        <div className="field">
          <label className="field-label" htmlFor="p">
            رمز عبور
          </label>
          <input id="p" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
        </div>
        {m.isError && (
          <div className="form-error" role="alert">
            {errorText(m.error)}
          </div>
        )}
        <button className="btn primary" type="submit" disabled={m.isPending}>
          {m.isPending ? 'در حال ورود…' : 'ورود'}
        </button>
        {USE_MOCK && (
          <p className="small muted">
            حالت داده نمونه: هر نام کاربری و رمزی پذیرفته می‌شود. نام‌هایی که با viewer شروع شوند نقش «بیننده» می‌گیرند، بقیه «ویرایشگر».
          </p>
        )}
      </form>
    </div>
  );
}
