import { lazy, Suspense, type ReactNode } from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { MutationCache, QueryCache, QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { ApiError } from './api/client';
import { Layout } from './components/Layout';
import { ErrorState, Loading } from './components/States';
import { useMe } from './lib/meta';
import Login from './pages/Login';

const Overview = lazy(() => import('./pages/Overview'));
const Prices = lazy(() => import('./pages/Prices'));
const Fx = lazy(() => import('./pages/Fx'));
const Ratios = lazy(() => import('./pages/Ratios'));
const Margins = lazy(() => import('./pages/Margins'));
const Balance = lazy(() => import('./pages/Balance'));
const Codal = lazy(() => import('./pages/Codal'));
const Global = lazy(() => import('./pages/Global'));
const Quality = lazy(() => import('./pages/Quality'));
const Admin = lazy(() => import('./pages/admin/Admin'));

function on401(e: unknown) {
  if (e instanceof ApiError && e.status === 401) queryClient.setQueryData(['me'], null);
}

export const queryClient = new QueryClient({
  queryCache: new QueryCache({ onError: on401 }),
  mutationCache: new MutationCache({ onError: on401 }),
  defaultOptions: {
    queries: {
      staleTime: 60_000,
      refetchOnWindowFocus: false,
      retry: (n, e) => !(e instanceof ApiError && e.status >= 400 && e.status < 500) && n < 2,
    },
  },
});

function Gate() {
  const me = useMe();
  if (me.isPending) return <Loading text="بررسی ورود…" />;
  if (me.isError) return <ErrorState error={me.error} retry={() => me.refetch()} />;
  if (!me.data) return <Login />;
  const editor = me.data.role === 'editor';
  return (
    <Routes>
      <Route element={<Layout me={me.data} />}>
        <Route index element={<Lazy el={<Overview />} />} />
        <Route path="prices" element={<Lazy el={<Prices />} />} />
        <Route path="fx" element={<Lazy el={<Fx />} />} />
        <Route path="ratios" element={<Lazy el={<Ratios />} />} />
        <Route path="margins" element={<Lazy el={<Margins />} />} />
        <Route path="balance" element={<Lazy el={<Balance />} />} />
        <Route path="codal" element={<Lazy el={<Codal />} />} />
        <Route path="global/*" element={<Lazy el={<Global />} />} />
        <Route path="quality" element={<Lazy el={<Quality />} />} />
        <Route
          path="admin/*"
          element={editor ? <Lazy el={<Admin />} /> : <ErrorState error={new ApiError(403, 'forbidden')} />}
        />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}

function Lazy({ el }: { el: ReactNode }) {
  return <Suspense fallback={<Loading />}>{el}</Suspense>;
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <Gate />
      </BrowserRouter>
    </QueryClientProvider>
  );
}
