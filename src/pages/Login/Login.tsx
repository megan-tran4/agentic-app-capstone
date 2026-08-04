import { useState, type FormEvent } from 'react';
import './Login.css';

type LoginProps = {
  setToken: (token: { token: string; employeeId?: string }) => void;
};

async function loginUser(credentials: { username: string; password: string }) {
  const response = await fetch('http://localhost:8000/login', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json'
    },
    body: JSON.stringify({
      username: credentials.username,
      password: credentials.password
    })
  });

  if (!response.ok) {
    throw new Error(`Login failed: ${response.statusText}`);
  }

  return response.json();
}

export default function Login({ setToken }: LoginProps) {
  const [username, setUserName] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const handleSubmit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    setError(null);
    setLoading(true);

    try {
      const loginResponse = await loginUser({ username, password });

      if (loginResponse?.token) {
        setToken({
          token: loginResponse.token,
          employeeId: loginResponse.employee_id || loginResponse.employeeId || username
        });
      } else if (loginResponse?.message === 'Login successful') {
        setToken({ token: `demo-${username}`, employeeId: username });
      } else {
        throw new Error(loginResponse?.message || 'Invalid credentials');
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'An error occurred during login');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div>
      <form onSubmit={handleSubmit}>
        <label>
          <p>Username</p>
          <input
            type="text"
            value={username}
            onChange={(e) => setUserName(e.target.value)}
            disabled={loading}
          />
        </label>
        <label>
          <p>Password</p>
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            disabled={loading}
          />
        </label>
        {error && <p>{error}</p>}
        <div>
          <button type="submit" disabled={loading}>
            {loading ? 'Logging in...' : 'Submit'}
          </button>
        </div>
      </form>
    </div>
  );
}

