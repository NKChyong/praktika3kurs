import { useState, type FormEvent } from "react";
import { Link, useLocation } from "react-router";
import { getErrorMessage } from "../api/client";
import { useAuth } from "../components/AuthContext";

const loginPattern = /^[A-Za-z0-9][A-Za-z0-9._-]{2,49}$/;

export function LoginPage() {
  const { login } = useAuth();
  const location = useLocation();
  const [loginValue, setLoginValue] = useState("");
  const [password, setPassword] = useState("");
  const [fieldError, setFieldError] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const submit = async (event: FormEvent) => {
    event.preventDefault(); setFieldError(""); setError("");
    if (!loginPattern.test(loginValue)) {
      setFieldError("От 3 до 50 символов; первый — буква или цифра, далее также точка, дефис или подчёркивание.");
      return;
    }
    if (password.length < 8 || password.length > 128) {
      setFieldError("Пароль должен содержать от 8 до 128 символов."); return;
    }
    setLoading(true);
    try { await login({ login: loginValue, password }); }
    catch (requestError) { setError(getErrorMessage(requestError)); }
    finally { setLoading(false); }
  };

  return <main className="auth-page"><section className="auth-card" aria-labelledby="login-title">
    <Link className="auth-brand" to="/">DZMainor</Link>
    <h1 id="login-title">Вход</h1><p className="auth-subtitle">Войдите, чтобы работать с бизнес-точками.</p>
    <form className="auth-form" onSubmit={submit} noValidate>
      <label htmlFor="login">Логин<input id="login" name="login" autoComplete="username" minLength={3} maxLength={50} pattern="[A-Za-z0-9][A-Za-z0-9._-]{2,49}" value={loginValue} onChange={(e) => setLoginValue(e.target.value)} required aria-describedby="login-error" /></label>
      <label htmlFor="password">Пароль<input id="password" name="password" type="password" autoComplete="current-password" minLength={8} maxLength={128} value={password} onChange={(e) => setPassword(e.target.value)} required /></label>
      <div id="login-error" className="auth-error" role="alert">{fieldError || error}</div>
      <button className="button auth-submit" disabled={loading}>{loading ? "Вход…" : "Войти"}</button>
    </form>
    <p className="auth-switch">Нет аккаунта? <Link to="/register" state={location.state}>Зарегистрироваться</Link></p>
  </section></main>;
}
