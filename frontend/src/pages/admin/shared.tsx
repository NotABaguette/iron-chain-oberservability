import { errorText } from '../../components/States';
import { useMeta } from '../../lib/meta';

export function MutationMsg({ m, ok }: { m: { isError: boolean; isSuccess: boolean; error: unknown }; ok?: string }) {
  if (m.isError)
    return (
      <span className="form-error" role="alert">
        {errorText(m.error)}
      </span>
    );
  if (m.isSuccess && ok)
    return (
      <span className="form-ok" role="status">
        {ok}
      </span>
    );
  return null;
}

export function useProductOptions() {
  const meta = useMeta();
  return [...(meta.data?.products ?? [])].sort((a, b) => a.sort_order - b.sort_order).map((p) => ({ value: p.code, label: p.name_fa }));
}

