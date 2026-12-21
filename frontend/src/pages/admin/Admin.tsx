import { useState } from 'react';
import { Navigate, NavLink, Route, Routes, useLocation, useSearchParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { admin } from '../../api/client';
import type { AdminLink, AdminUser, LinkInput, Role } from '../../api/types';
import { SelectField } from '../../components/Controls';
import { DataTable } from '../../components/DataTable';
import { ADMIN_NAV, Page } from '../../components/Layout';
import { Empty, Q } from '../../components/States';
import { CARRIER_LABEL, CARRIER_UNIT, faDigits, jDate, num, pct, ROLE_LABEL, rial, STATUS_LABEL } from '../../fa';
import { useMonths } from '../../lib/meta';
import { globalSearch } from '../../lib/params';
import { ManualPrices, MappingQueue, NationalStats } from './AdminData';
import { DataSources } from './DataSources';
import { MutationMsg, useProductOptions } from './shared';

export default function Admin() {
  const [sp] = useSearchParams();
  const search = globalSearch(sp);
  const { pathname } = useLocation();
  const current = ADMIN_NAV.find((n) => pathname.startsWith(n.to));
  return (
    <Page title="مدیریت داده" sub={current?.label}>
      <nav className="tabs" aria-label="بخش‌های مدیریت داده" style={{ flexWrap: 'wrap' }}>
        {ADMIN_NAV.map((n) => (
          <NavLink key={n.to} to={{ pathname: n.to, search }}>
            {n.label}
          </NavLink>
        ))}
      </nav>
      <Routes>
        <Route index element={<Navigate to="mapping" replace />} />
        <Route path="mapping" element={<MappingQueue />} />
        <Route path="national" element={<NationalStats />} />
        <Route path="links" element={<Links />} />
        <Route path="tariffs" element={<Tariffs />} />
        <Route path="ratios" element={<OfficialRatios />} />
        <Route path="prices" element={<ManualPrices />} />
        <Route path="runs" element={<Runs />} />
        <Route path="data" element={<DataSources />} />
        <Route path="users" element={<Users />} />
        <Route path="*" element={<Navigate to="mapping" replace />} />
      </Routes>
    </Page>
  );
}

// ------------------------------------------------------------------ chain links
function Links() {
  const q = useQuery({ queryKey: ['admin', 'links'], queryFn: admin.links });
  return (
    <div className="panel">
      <div className="panel-head">
        <h2>حلقه‌های زنجیره، ضرایب مصرف و نُرم انرژی</h2>
        <span className="unit">تن ورودی به ازای هر تن خروجی · گاز: مترمکعب/تن · برق: کیلووات‌ساعت/تن</span>
      </div>
      <p className="note warn">این ضرایب مقادیر پیش‌فرض‌اند و باید توسط کارشناس واحدها بازبینی شوند.</p>
      <Q q={q} isEmpty={(d) => d.length === 0} empty={<Empty title="هیچ حلقه‌ای تعریف نشده است" hint="حلقه‌ها از فایل seeds/chain_links بارگذاری می‌شوند." />}>
        {(rows) => (
          <div className="table-wrap tall">
            <table className="data">
              <thead>
                <tr>
                  <th>حلقه</th>
                  <th>ورودی‌ها (تن به ازای تن)</th>
                  <th className="n">گاز (مترمکعب/تن)</th>
                  <th className="n">برق (کیلووات‌ساعت/تن)</th>
                  <th>یادداشت</th>
                  <th className="sticky-end" />
                </tr>
              </thead>
              <tbody>
                {rows.map((l) => (
                  <LinkRow key={l.code} l={l} />
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Q>
    </div>
  );
}

function LinkRow({ l }: { l: AdminLink }) {
  const qc = useQueryClient();
  const products = useProductOptions();
  const [inputs, setInputs] = useState<LinkInput[]>(l.inputs);
  const [gas, setGas] = useState(String(l.gas_m3));
  const [elec, setElec] = useState(String(l.elec_kwh));
  const [note, setNote] = useState(l.note ?? '');
  const m = useMutation({
    mutationFn: () => admin.updateLink(l.code, { inputs, gas_m3: Number(gas), elec_kwh: Number(elec), note: note || null }),
    onSuccess: () => qc.invalidateQueries(),
  });
  const name = products.find((p) => p.value === l.output)?.label ?? l.output;
  return (
    <tr>
      <td>
        <div style={{ fontWeight: 600 }}>{l.name_fa}</div>
        <div className="small muted">خروجی: {name}</div>
      </td>
      <td>
        {inputs.map((inp, i) => (
          <div key={i} style={{ display: 'flex', gap: 6, marginBottom: 4, alignItems: 'center' }}>
            <select
              aria-label="محصول ورودی"
              value={inp.product}
              onChange={(e) => setInputs(inputs.map((x, k) => (k === i ? { ...x, product: e.target.value } : x)))}
            >
              {products.map((p) => (
                <option key={p.value} value={p.value}>
                  {p.label}
                </option>
              ))}
            </select>
            <input
              type="number"
              step="0.01"
              min="0"
              aria-label="تن به ازای تن"
              value={inp.tons_per_ton}
              onChange={(e) => setInputs(inputs.map((x, k) => (k === i ? { ...x, tons_per_ton: Number(e.target.value) } : x)))}
              style={{ width: 80 }}
            />
            <button className="btn small danger" type="button" onClick={() => setInputs(inputs.filter((_, k) => k !== i))} aria-label="حذف ورودی">
              ×
            </button>
          </div>
        ))}
        <button className="btn small" type="button" onClick={() => setInputs([...inputs, { product: products[0]?.value ?? '', tons_per_ton: 1 }])}>
          + ورودی
        </button>
      </td>
      <td className="n">
        <input type="number" min="0" aria-label="نُرم گاز" value={gas} onChange={(e) => setGas(e.target.value)} style={{ width: 90 }} />
      </td>
      <td className="n">
        <input type="number" min="0" aria-label="نُرم برق" value={elec} onChange={(e) => setElec(e.target.value)} style={{ width: 90 }} />
      </td>
      <td>
        <input aria-label={`یادداشت ${l.name_fa}`} value={note} onChange={(e) => setNote(e.target.value)} style={{ minWidth: 150 }} />
      </td>
      <td className="sticky-end">
        <button className="btn small primary" onClick={() => m.mutate()} disabled={m.isPending || inputs.length === 0}>
          ذخیره
        </button>{' '}
        <MutationMsg m={m} ok="ذخیره شد؛ حاشیه‌ها دوباره محاسبه می‌شوند" />
      </td>
    </tr>
  );
}

// ------------------------------------------------------------------ tariffs
function Tariffs() {
  const qc = useQueryClient();
  const months = useMonths();
  const q = useQuery({ queryKey: ['admin', 'tariffs'], queryFn: admin.tariffs });
  const [carrier, setCarrier] = useState<'gas' | 'elec'>('gas');
  const [ym, setYm] = useState('');
  const [value, setValue] = useState('');
  const [note, setNote] = useState('');
  const add = useMutation({
    mutationFn: () => admin.addTariff({ carrier, ym: ym || months[months.length - 1], rial_per_unit: Number(value), note: note || null }),
    onSuccess: () => {
      setValue('');
      setNote('');
      qc.invalidateQueries();
    },
  });
  const del = useMutation({ mutationFn: admin.deleteTariff, onSuccess: () => qc.invalidateQueries() });
  return (
    <div className="panel">
      <div className="panel-head">
        <h2>تعرفه‌های انرژی</h2>
        <span className="unit">ریال به ازای هر مترمکعب گاز / کیلووات‌ساعت برق · هر تعرفه از ماه خود تا تعرفه بعدی معتبر است</span>
      </div>
      <p className="note">
        حاشیه «نُرم × تعرفه» فقط برای ماه‌هایی محاسبه می‌شود که برای هر دو حامل تعرفه‌ای از همان ماه یا پیش از آن ثبت شده باشد. برای پر کردن سال‌های قبل، تعرفه همان سال‌ها را با ماه شروعشان وارد کنید.
      </p>
      <form
        className="form-row"
        style={{ marginBottom: 12 }}
        onSubmit={(e) => {
          e.preventDefault();
          add.mutate();
        }}
      >
        <SelectField label="حامل" value={carrier} options={[{ value: 'gas', label: 'گاز' }, { value: 'elec', label: 'برق' }]} onChange={(v) => setCarrier(v as 'gas' | 'elec')} />
        <SelectField label="از ماه" value={ym || months[months.length - 1] || ''} options={[...months].reverse().map((m) => ({ value: m, label: jDate(m) }))} onChange={setYm} />
        <label className="field">
          <span className="field-label">ریال بر واحد</span>
          <input type="number" min="0" required value={value} onChange={(e) => setValue(e.target.value)} />
        </label>
        <label className="field">
          <span className="field-label">یادداشت / منبع</span>
          <input value={note} onChange={(e) => setNote(e.target.value)} />
        </label>
        <button className="btn primary" type="submit" disabled={add.isPending}>
          افزودن
        </button>
        <MutationMsg m={add} ok="افزوده شد" />
      </form>
      <Q q={q} isEmpty={(d) => d.length === 0} empty={<Empty title="هنوز تعرفه‌ای ثبت نشده است" hint="بدون تعرفه، حاشیه پس از انرژی محاسبه نمی‌شود. از فرم بالا وارد کنید." />}>
        {(rows) => (
          <DataTable
            caption="تعرفه‌ها"
            rows={rows}
            rowKey={(r) => String(r.id)}
            columns={[
              { key: 'c', label: 'حامل', render: (r) => CARRIER_LABEL[r.carrier] },
              { key: 'ym', label: 'از ماه', render: (r) => jDate(r.ym) },
              { key: 'v', label: 'ریال بر واحد', numeric: true, render: (r) => `${rial(r.rial_per_unit)} / ${CARRIER_UNIT[r.carrier] ?? ''}` },
              { key: 'n', label: 'یادداشت', render: (r) => r.note ?? '' },
              {
                key: 'd',
                label: '',
                stickyEnd: true,
                render: (r) => (
                  <button className="btn small danger" onClick={() => confirm('این تعرفه حذف شود؟') && del.mutate(r.id)} disabled={del.isPending}>
                    حذف
                  </button>
                ),
              },
            ]}
          />
        )}
      </Q>
      <MutationMsg m={del} />
    </div>
  );
}

// ------------------------------------------------------------------ official ratios
function OfficialRatios() {
  const qc = useQueryClient();
  const products = useProductOptions();
  const months = useMonths();
  const q = useQuery({ queryKey: ['admin', 'official-ratios'], queryFn: admin.officialRatios });
  const [f, setF] = useState({ product: 'concentrate', ref_product: 'billet', min_pct: '', max_pct: '', from: '', to: '', note: '' });
  const add = useMutation({
    mutationFn: () =>
      admin.addOfficialRatio({
        product: f.product,
        ref_product: f.ref_product,
        min_pct: f.min_pct === '' ? null : Number(f.min_pct),
        max_pct: f.max_pct === '' ? null : Number(f.max_pct),
        from: f.from || months[months.length - 1],
        to: f.to || null,
        note: f.note || null,
      }),
    onSuccess: () => qc.invalidateQueries(),
  });
  const del = useMutation({ mutationFn: admin.deleteOfficialRatio, onSuccess: () => qc.invalidateQueries() });
  const name = (c: string) => products.find((p) => p.value === c)?.label ?? c;
  const monthOpts = [...months].reverse().map((m) => ({ value: m, label: jDate(m) }));
  return (
    <div className="panel">
      <div className="panel-head">
        <h2>نسبت‌های رسمی قیمت‌گذاری</h2>
        <span className="unit">درصد قیمت محصول مرجع، با تاریخ اعتبار</span>
      </div>
      <form
        className="form-row"
        style={{ marginBottom: 12 }}
        onSubmit={(e) => {
          e.preventDefault();
          if (f.min_pct === '' && f.max_pct === '') return;
          add.mutate();
        }}
      >
        <SelectField label="محصول" value={f.product} options={products} onChange={(v) => setF({ ...f, product: v })} />
        <SelectField label="نسبت به" value={f.ref_product} options={products} onChange={(v) => setF({ ...f, ref_product: v })} />
        <label className="field">
          <span className="field-label">حداقل ٪</span>
          <input type="number" step="0.1" value={f.min_pct} onChange={(e) => setF({ ...f, min_pct: e.target.value })} style={{ width: 90 }} />
        </label>
        <label className="field">
          <span className="field-label">حداکثر ٪</span>
          <input type="number" step="0.1" value={f.max_pct} onChange={(e) => setF({ ...f, max_pct: e.target.value })} style={{ width: 90 }} />
        </label>
        <SelectField label="از ماه" value={f.from || monthOpts[0]?.value || ''} options={monthOpts} onChange={(v) => setF({ ...f, from: v })} />
        <SelectField label="تا ماه" value={f.to} options={[{ value: '', label: 'تا اطلاع ثانوی' }, ...monthOpts]} onChange={(v) => setF({ ...f, to: v })} />
        <label className="field">
          <span className="field-label">یادداشت / مصوبه</span>
          <input value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} />
        </label>
        <button className="btn primary" type="submit" disabled={add.isPending}>
          افزودن
        </button>
        <MutationMsg m={add} ok="افزوده شد" />
      </form>
      <Q q={q} isEmpty={(d) => d.length === 0} empty={<Empty title="نسبت رسمی‌ای ثبت نشده است" hint="از فرم بالا وارد کنید؛ در صفحه «نسبت‌ها» به‌صورت ناحیه نمایش داده می‌شود." />}>
        {(rows) => (
          <DataTable
            caption="نسبت‌های رسمی"
            rows={rows}
            rowKey={(r) => String(r.id)}
            columns={[
              { key: 'p', label: 'محصول', render: (r) => name(r.product) },
              { key: 'r', label: 'نسبت به', render: (r) => name(r.ref_product) },
              { key: 'min', label: 'حداقل', numeric: true, render: (r) => pct(r.min_pct) },
              { key: 'max', label: 'حداکثر', numeric: true, render: (r) => pct(r.max_pct) },
              { key: 'f', label: 'از', render: (r) => jDate(r.from) },
              { key: 't', label: 'تا', render: (r) => (r.to ? jDate(r.to) : 'تا اطلاع ثانوی') },
              { key: 'n', label: 'یادداشت', render: (r) => r.note ?? '' },
              {
                key: 'd',
                label: '',
                stickyEnd: true,
                render: (r) => (
                  <button className="btn small danger" onClick={() => confirm('این نسبت رسمی حذف شود؟') && del.mutate(r.id)}>
                    حذف
                  </button>
                ),
              },
            ]}
          />
        )}
      </Q>
    </div>
  );
}

// ------------------------------------------------------------------ collector runs
function Runs() {
  const q = useQuery({ queryKey: ['admin', 'runs'], queryFn: () => admin.collectorRuns(50) });
  return (
    <div className="panel">
      <div className="panel-head">
        <h2>اجرای جمع‌آورها</h2>
        <span className="unit">۵۰ اجرای آخر</span>
      </div>
      <Q q={q} isEmpty={(d) => d.length === 0} empty={<Empty title="هنوز هیچ جمع‌آوری اجرا نشده است" hint="زمان‌بند را راه‌اندازی کنید (سرور لینوکس: systemctl start orechain-scheduler؛ ویندوز: scripts/run_scheduler.ps1) یا جمع‌آورها را از خط فرمان اجرا کنید." />}>
        {(rows) => (
          <DataTable
            caption="اجرای جمع‌آورها"
            tall
            rows={rows}
            rowKey={(r, i) => (r.id != null ? String(r.id) : `${r.collector}-${r.started_at}-${i}`)}
            rowClass={(r) => (r.status === 'failed' ? 'flag' : undefined)}
            columns={[
              { key: 'c', label: 'جمع‌آور', render: (r) => <span className="ltr">{r.collector}</span> },
              { key: 'w', label: 'بازه', render: (r) => <span className="ltr">{faDigits(r.window)}</span> },
              {
                key: 's',
                label: 'وضعیت',
                render: (r) => <span className={`badge ${r.status === 'ok' ? 'good' : r.status === 'failed' ? 'bad' : ''}`}>{r.status === 'ok' ? '✓ ' : r.status === 'failed' ? '✕ ' : ''}{STATUS_LABEL[r.status] ?? r.status}</span>,
              },
              { key: 'r', label: 'ردیف', numeric: true, render: (r) => num(r.rows) },
              { key: 'st', label: 'شروع', render: (r) => <span className="ltr">{r.started_at ? faDigits(r.started_at) : ''}</span> },
              { key: 'f', label: 'پایان', render: (r) => <span className="ltr">{r.finished_at ? faDigits(r.finished_at) : ''}</span> },
              { key: 'e', label: 'خطا', render: (r) => (r.error ? <span className="down wrap-cell">{r.error}</span> : '') },
            ]}
          />
        )}
      </Q>
    </div>
  );
}

// ------------------------------------------------------------------ users
function Users() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ['admin', 'users'], queryFn: admin.users });
  const [u, setU] = useState({ username: '', password: '', role: 'viewer' as Role });
  const add = useMutation({
    mutationFn: () => admin.addUser(u),
    onSuccess: () => {
      setU({ username: '', password: '', role: 'viewer' });
      qc.invalidateQueries({ queryKey: ['admin', 'users'] });
    },
  });
  return (
    <div className="panel">
      <div className="panel-head">
        <h2>کاربران</h2>
      </div>
      <form
        className="form-row"
        style={{ marginBottom: 12 }}
        onSubmit={(e) => {
          e.preventDefault();
          add.mutate();
        }}
      >
        <label className="field">
          <span className="field-label">نام کاربری</span>
          <input required autoComplete="off" value={u.username} onChange={(e) => setU({ ...u, username: e.target.value })} />
        </label>
        <label className="field">
          <span className="field-label">رمز عبور</span>
          <input type="password" required autoComplete="new-password" value={u.password} onChange={(e) => setU({ ...u, password: e.target.value })} />
        </label>
        <SelectField label="نقش" value={u.role} options={[{ value: 'viewer', label: ROLE_LABEL.viewer }, { value: 'editor', label: ROLE_LABEL.editor }]} onChange={(v) => setU({ ...u, role: v as Role })} />
        <button className="btn primary" type="submit" disabled={add.isPending}>
          افزودن کاربر
        </button>
        <MutationMsg m={add} ok="کاربر افزوده شد" />
      </form>
      <Q q={q}>
        {(rows) => (
          <div className="table-wrap">
            <table className="data">
              <thead>
                <tr>
                  <th>نام کاربری</th>
                  <th>نقش</th>
                  <th>فعال</th>
                  <th>رمز جدید (اختیاری)</th>
                  <th className="sticky-end" />
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <UserRow key={r.id} u={r} />
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Q>
    </div>
  );
}

function UserRow({ u }: { u: AdminUser }) {
  const qc = useQueryClient();
  const [role, setRole] = useState<Role>(u.role);
  const [active, setActive] = useState(u.active);
  const [password, setPassword] = useState('');
  const m = useMutation({
    mutationFn: () => admin.updateUser(u.id, { role, active, ...(password ? { password } : {}) }),
    onSuccess: () => {
      setPassword('');
      qc.invalidateQueries({ queryKey: ['admin', 'users'] });
    },
  });
  return (
    <tr>
      <td className="ltr">{u.username}</td>
      <td>
        <select aria-label={`نقش ${u.username}`} value={role} onChange={(e) => setRole(e.target.value as Role)}>
          <option value="viewer">{ROLE_LABEL.viewer}</option>
          <option value="editor">{ROLE_LABEL.editor}</option>
        </select>
      </td>
      <td>
        <input type="checkbox" aria-label={`فعال بودن ${u.username}`} checked={active} onChange={(e) => setActive(e.target.checked)} />
      </td>
      <td>
        <input type="password" autoComplete="new-password" aria-label={`رمز جدید ${u.username}`} value={password} onChange={(e) => setPassword(e.target.value)} />
      </td>
      <td className="sticky-end">
        <button className="btn small primary" onClick={() => m.mutate()} disabled={m.isPending}>
          ذخیره
        </button>{' '}
        <MutationMsg m={m} ok="ذخیره شد" />
      </td>
    </tr>
  );
}
