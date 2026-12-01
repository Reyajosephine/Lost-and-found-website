/* Authentication handlers for User Login, Admin Login, Register, Forgot & Reset Password */
(function () {
  async function handleLogin(event, isAdmin = false) {
    event.preventDefault();
    const form = event.target;
    const btn = form.querySelector("button[type='submit']");
    const errorBox = document.getElementById("auth-error");
    if (errorBox) errorBox.classList.add("hidden");

    const payload = {
      email: form.email.value.trim(),
      password: form.password.value,
    };

    try {
      if (btn) btn.disabled = true;
      const endpoint = isAdmin ? "/auth/admin-login" : "/auth/login";
      const res = await CF.api.post(endpoint, payload);
      CF.showToast(res.data.message || "Signed in successfully.");
      const role = res.data?.user?.role;
      if (isAdmin || role === "admin" || role === "super_admin") {
        window.location.href = isAdmin ? "/admin/dashboard" : "/dashboard";
      } else {
        window.location.href = "/dashboard";
      }
    } catch (err) {
      const msg = CF.extractError(err, "Authentication failed.");
      if (errorBox) {
        errorBox.textContent = msg;
        errorBox.classList.remove("hidden");
      } else {
        CF.showToast(msg, "error");
      }
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  async function handleRegister(event) {
    event.preventDefault();
    const form = event.target;
    const btn = form.querySelector("button[type='submit']");
    const errorBox = document.getElementById("auth-error");
    const successBox = document.getElementById("auth-success");
    if (errorBox) errorBox.classList.add("hidden");
    if (successBox) successBox.classList.add("hidden");

    const payload = {
      full_name: form.full_name.value.trim(),
      email: form.email.value.trim(),
      password: form.password.value,
      confirm_password: form.confirm_password.value,
      department: form.department.value.trim(),
      year_of_study: form.year_of_study.value.trim(),
      user_type: form.user_type.value,
    };

    try {
      if (btn) btn.disabled = true;
      const res = await CF.api.post("/auth/register", payload);
      if (successBox) {
        successBox.textContent = res.data.message;
        successBox.classList.remove("hidden");
      }
      form.reset();
      CF.showToast("Account created! Verify your college email to continue.");
    } catch (err) {
      const msg = CF.extractError(err, "Registration failed.");
      if (errorBox) {
        errorBox.textContent = msg;
        errorBox.classList.remove("hidden");
      } else {
        CF.showToast(msg, "error");
      }
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  async function handleForgotPassword(event) {
    event.preventDefault();
    const form = event.target;
    const btn = form.querySelector("button[type='submit']");
    const statusBox = document.getElementById("auth-success");
    try {
      if (btn) btn.disabled = true;
      const res = await CF.api.post("/auth/forgot-password", { email: form.email.value.trim() });
      if (statusBox) {
        statusBox.textContent = res.data.message;
        statusBox.classList.remove("hidden");
      }
      CF.showToast("Password reset instructions sent if the account exists.");
    } catch (err) {
      CF.showToast(CF.extractError(err, "Unable to request password reset."), "error");
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  async function handleResetPassword(event) {
    event.preventDefault();
    const form = event.target;
    const btn = form.querySelector("button[type='submit']");
    const errorBox = document.getElementById("auth-error");
    if (errorBox) errorBox.classList.add("hidden");

    // Extract access_token from URL hash (#access_token=...) or query param (?token=...)
    const hashParams = new URLSearchParams(window.location.hash.replace(/^#/, ""));
    const queryParams = new URLSearchParams(window.location.search);
    const token =
      hashParams.get("access_token") || queryParams.get("token") || form.access_token?.value || "";

    if (!token) {
      if (errorBox) {
        errorBox.textContent = "Missing password reset token from email link.";
        errorBox.classList.remove("hidden");
      }
      return;
    }

    try {
      if (btn) btn.disabled = true;
      const res = await CF.api.post("/auth/reset-password", {
        access_token: token,
        new_password: form.new_password.value,
        confirm_password: form.confirm_password.value,
      });
      CF.showToast(res.data.message);
      setTimeout(() => {
        window.location.href = "/login";
      }, 1500);
    } catch (err) {
      const msg = CF.extractError(err, "Unable to reset password.");
      if (errorBox) {
        errorBox.textContent = msg;
        errorBox.classList.remove("hidden");
      }
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  async function logout() {
    try {
      await CF.api.post("/auth/logout");
    } catch (_err) {
      // ignore
    } finally {
      window.location.href = window.location.pathname.startsWith("/admin") ? "/admin/login" : "/login";
    }
  }

  window.CFAuth = {
    handleLogin,
    handleRegister,
    handleForgotPassword,
    handleResetPassword,
    logout,
  };
})();
