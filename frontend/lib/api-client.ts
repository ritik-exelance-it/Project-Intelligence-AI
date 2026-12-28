import axios, { AxiosInstance, AxiosError } from 'axios';

class APIClient {
  private client: AxiosInstance;

  constructor() {
    this.client = axios.create({
      baseURL: '',
      headers: {
        'Content-Type': 'application/json',
      },
    });
  }

  setAuthToken(token: string) {
    this.client.defaults.headers.common['Authorization'] = `Bearer ${token}`;
  }

  clearAuthToken() {
    delete this.client.defaults.headers.common['Authorization'];
  }

  getAuthHeader(): string {
    const authorization = this.client.defaults.headers.common['Authorization'];
    return typeof authorization === 'string' ? authorization : '';
  }

  async get<T>(url: string, config = {}) {
    try {
      const response = await this.client.get<T>(url, config);
      return response.data;
    } catch (error) {
      this.handleError(error);
    }
  }

  async post<T>(url: string, data?: unknown, config = {}) {
    try {
      const response = await this.client.post<T>(url, data, config);
      return response.data;
    } catch (error) {
      this.handleError(error);
    }
  }

  async patch<T>(url: string, data?: unknown, config = {}) {
    try {
      const response = await this.client.patch<T>(url, data, config);
      return response.data;
    } catch (error) {
      this.handleError(error);
    }
  }

  async delete<T>(url: string, config = {}) {
    try {
      const response = await this.client.delete<T>(url, config);
      return response.data;
    } catch (error) {
      this.handleError(error);
    }
  }

  private handleError(error: unknown): never {
    if (axios.isAxiosError(error)) {
      const axiosError = error as AxiosError<{ detail?: string }>;
      const responseData = axiosError.response?.data;
      const detail =
        typeof responseData === 'object' && responseData !== null
          ? responseData.detail
          : undefined;
      const message =
        detail ||
        (axiosError.code === 'ERR_NETWORK'
          ? 'Cannot reach the backend API. Check that FastAPI is running and the Projects route is available.'
          : axiosError.message);
      throw new Error(message);
    }
    throw error;
  }
}

export const apiClient = new APIClient();
