import './App.css';
import './pages/Chatbot/Chatbot.css';
import './pages/Login/Login.css';
import Chatbot from './pages/Chatbot/Chatbot';
import Login from './pages/Login/Login';
import useToken from './useToken';

function App() {
  const { token, employeeId, setToken } = useToken();

  return (
    <div className="wrapper">
      {token ? <Chatbot employeeId={employeeId} /> : <Login setToken={setToken} />}
    </div>
  );
}

export default App;
