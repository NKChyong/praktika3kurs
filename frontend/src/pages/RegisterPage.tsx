import { useState, type FormEvent } from "react";
import { Link, useLocation } from "react-router";
import { getErrorMessage } from "../api/client";
import { useAuth } from "../components/AuthContext";

const loginPattern = /^[A-Za-z0-9][A-Za-z0-9._-]{2,49}$/;

export function RegisterPage() {
  const { register } = useAuth();
  const location = useLocation();
  const [login, setLogin] = useState("");
  const [password, setPassword] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const [errors, setErrors] = useState<string[]>([]);
  const [requestError, setRequestError] = useState("");
  const [loading, setLoading] = useState(false);
  const submit = async (event: FormEvent) => {
    event.preventDefault(); setRequestError("");
    const next: string[] = [];
    if (!loginPattern.test(login)) next.push("Логин: от 3 до 50 символов; первый — буква или цифра, далее также точка, дефис или подчёркивание.");
    if (password.length < 8 || password.length > 128) next.push("Пароль должен содержать от 8 до 128 символов.");
    if (password !== confirmation) next.push("Пароли не совпадают.");
    setErrors(next); if (next.length) return;
    setLoading(true);
    try { await register({ login, password }); }
    catch (error) { setRequestError(getErrorMessage(error)); }
    finally { setLoading(false); }
  };

  return <main className="auth-page"><section className="auth-card" aria-labelledby="register-title">
    <Link className="auth-brand" to="/">DZMainor</Link>
    <h1 id="register-title">Регистрация</h1><p className="auth-subtitle">Создайте аккаунт для сохранения своих бизнес-точек.</p>
    <form className="auth-form" onSubmit={submit} noValidate>
      <label htmlFor="register-login">Логин<input id="register-login" autoComplete="username" minLength={3} maxLength={50} pattern="[A-Za-z0-9][A-Za-z0-9._-]{2,49}" value={login} onChange={(e) => setLogin(e.target.value)} required /></label>
      <p className="field-hint">Латинские буквы, цифры, точка, дефис и подчёркивание.</p>
      <label htmlFor="new-password">Пароль<input id="new-password" type="password" autoComplete="new-password" minLength={8} maxLength={128} value={password} onChange={(e) => setPassword(e.target.value)} required /></label>
      <label htmlFor="password-confirmation">Повторите пароль<input id="password-confirmation" type="password" autoComplete="new-password" minLength={8} maxLength={128} value={confirmation} onChange={(e) => setConfirmation(e.target.value)} required /></label>
      <div className="auth-error" role="alert">{requestError || (errors.length > 0 && <ul>{errors.map((error) => <li key={error}>{error}</li>)}</ul>)}</div>
      <button className="button auth-submit" disabled={loading}>{loading ? "Создание…" : "Создать аккаунт"}</button>
    </form>
    <p className="auth-switch">Уже есть аккаунт? <Link to="/login" state={location.state}>Войти</Link></p>
  </section></main>;
}
