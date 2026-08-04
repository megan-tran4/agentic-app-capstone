import { useState } from 'react';

type TokenData = {
  token: string | null;
  employeeId: string | null;
};

export default function useToken() {
  const getTokenData = (): TokenData => {
    // 1. Changed localStorage -> sessionStorage
    const tokenString = sessionStorage.getItem('token');
    if (!tokenString) {
      return { token: null, employeeId: null };
    }

    try {
      const userToken = JSON.parse(tokenString);
      const token = typeof userToken?.token === 'string' ? userToken.token : null;

      if (!token) {
        return { token: null, employeeId: null };
      }

      return {
        token,
        employeeId: typeof userToken?.employeeId === 'string' ? userToken.employeeId : null
      };
    } catch (error) {
      sessionStorage.removeItem('token');
      return { token: null, employeeId: null };
    }
  };

  const [tokenData, setTokenData] = useState(getTokenData());

  const saveToken = (userToken: { token: string; employeeId?: string }) => {
    // 2. Changed localStorage -> sessionStorage
    sessionStorage.setItem('token', JSON.stringify(userToken));
    setTokenData({
      token: userToken.token,
      employeeId: userToken.employeeId ?? null
    });
  };

  const removeToken = () => {
    // 3. Changed localStorage -> sessionStorage
    sessionStorage.removeItem('token');
    setTokenData({ token: null, employeeId: null });
  };

  return {
    setToken: saveToken,
    token: tokenData.token,
    employeeId: tokenData.employeeId,
    removeToken
  };
}

// import { useState } from 'react';

// type TokenData = {
//   token: string | null;
//   employeeId: string | null;
// };

// export default function useToken() {
//   const getTokenData = (): TokenData => {
//     const tokenString = localStorage.getItem('token');
//     if (!tokenString) {
//       return { token: null, employeeId: null };
//     }

//     try {
//       const userToken = JSON.parse(tokenString);
//       const token = typeof userToken?.token === 'string' ? userToken.token : null;

//       if (!token) {
//         return { token: null, employeeId: null };
//       }

//       return {
//         token,
//         employeeId: typeof userToken?.employeeId === 'string' ? userToken.employeeId : null
//       };
//     } catch (error) {
//       localStorage.removeItem('token');
//       return { token: null, employeeId: null };
//     }
//   };

//   const [tokenData, setTokenData] = useState(getTokenData());

//   const saveToken = (userToken: { token: string; employeeId?: string }) => {
//     localStorage.setItem('token', JSON.stringify(userToken));
//     setTokenData({
//       token: userToken.token,
//       employeeId: userToken.employeeId ?? null
//     });
//   };

//   const removeToken = () => {
//     localStorage.removeItem('token');
//     setTokenData({ token: null, employeeId: null });
//   };

//   return {
//     setToken: saveToken,
//     token: tokenData.token,
//     employeeId: tokenData.employeeId,
//     removeToken
//   };
// }