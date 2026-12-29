// One place that notices a dead login, whichever page made the request.
import axios from 'axios';

export function clearLogin() {
  localStorage.removeItem('token');
  localStorage.removeItem('user');
}

export function hasLiveLogin() {
  try {
    const part = localStorage.getItem('token').split('.')[1].replace(/-/g, '+').replace(/_/g, '/');
    return JSON.parse(atob(part)).exp * 1000 > Date.now();
  } catch {
    return false;
  }
}

let paused = false;

// A password change makes the old token fail before the new one arrives: ignore 401s meanwhile.
export async function whileReplacingToken(work) {
  paused = true;
  try {
    return await work();
  } finally {
    paused = false;
  }
}

function onRejected(status, sent) {
  const token = localStorage.getItem('token');
  // only a rejection of the current login counts, not a wrong password or a late reply to an old token
  if (paused || status !== 401 || !token || sent !== `Bearer ${token}`) return;
  clearLogin();
  if (!['/', '/login'].includes(window.location.pathname)) window.location.assign('/login');
}

axios.interceptors.response.use(undefined, (error) => {
  onRejected(error.response?.status, error.config?.headers?.Authorization);
  return Promise.reject(error);
});

const plainFetch = window.fetch.bind(window);
window.fetch = async (...args) => {
  const response = await plainFetch(...args);
  onRejected(response.status, args[1]?.headers?.Authorization);
  return response;
};
