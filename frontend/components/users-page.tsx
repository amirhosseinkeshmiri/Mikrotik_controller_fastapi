"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { LoadingPanel, StatePanel } from "@/components/state-panel";
import { UserDetailsDialog } from "@/components/user-details-dialog";
import { UserFormDialog } from "@/components/user-form-dialog";
import { UsersTable } from "@/components/users-table";
import {
  ApiError,
  createUser,
  deleteUser,
  getUsers,
  setUserEnabled,
  updateUser,
} from "@/services/api";
import type { HotspotUser, UserWritePayload } from "@/types/user";

type EditorState = { mode: "create" } | { mode: "edit"; user: HotspotUser } | null;
type ConfirmationState = { kind: "delete" | "status"; user: HotspotUser } | null;

function errorMessage(error: unknown, fallback: string): string {
  return error instanceof ApiError ? error.message : fallback;
}

export function UsersPage() {
  const [users, setUsers] = useState<HotspotUser[]>([]);
  const [searchInput, setSearchInput] = useState("");
  const [activeSearch, setActiveSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const [editor, setEditor] = useState<EditorState>(null);
  const [editorBusy, setEditorBusy] = useState(false);
  const [editorError, setEditorError] = useState<string | null>(null);
  const [confirmation, setConfirmation] = useState<ConfirmationState>(null);
  const [confirmationBusy, setConfirmationBusy] = useState(false);
  const [selectedUsername, setSelectedUsername] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const usersControllerRef = useRef<AbortController | null>(null);

  const loadUsers = useCallback(async (search: string) => {
    usersControllerRef.current?.abort();
    const controller = new AbortController();
    usersControllerRef.current = controller;
    setLoading(true);
    setError(false);
    try {
      const response = await getUsers(search, controller.signal);
      if (controller.signal.aborted) return;
      setUsers(response);
    } catch (loadError) {
      if (controller.signal.aborted || (loadError instanceof DOMException && loadError.name === "AbortError")) return;
      setUsers([]);
      setError(true);
    } finally {
      if (!controller.signal.aborted) setLoading(false);
    }
  }, []);

  useEffect(() => {
    const timer = setTimeout(() => void loadUsers(""), 0);
    return () => {
      clearTimeout(timer);
      usersControllerRef.current?.abort();
    };
  }, [loadUsers]);

  async function saveUser(payload: UserWritePayload) {
    if (!editor) return;
    setEditorBusy(true);
    setEditorError(null);
    try {
      if (editor.mode === "create") {
        await createUser(payload);
        setNotice("User created successfully.");
      } else {
        await updateUser(editor.user.mikrotik_username, payload);
        setNotice("User updated successfully.");
      }
      setEditor(null);
      await loadUsers(activeSearch);
    } catch (saveError) {
      setEditorError(errorMessage(saveError, "The user could not be saved. Try again."));
    } finally {
      setEditorBusy(false);
    }
  }

  async function runConfirmedAction() {
    if (!confirmation) return;
    setConfirmationBusy(true);
    try {
      if (confirmation.kind === "delete") {
        await deleteUser(confirmation.user.mikrotik_username);
        setNotice("User deleted.");
      } else {
        await setUserEnabled(confirmation.user.mikrotik_username, !confirmation.user.active);
        setNotice(confirmation.user.active ? "User disabled." : "User enabled.");
      }
      setConfirmation(null);
      await loadUsers(activeSearch);
    } catch (actionError) {
      setNotice(errorMessage(actionError, "The action could not be completed."));
      setConfirmation(null);
    } finally {
      setConfirmationBusy(false);
    }
  }

  const confirmationCopy = confirmation && (confirmation.kind === "delete"
    ? {
        title: `Delete ${confirmation.user.display_name}?`,
        description: "This permanently removes the hotspot account and its stored history. This action cannot be undone.",
        label: "Delete permanently",
        danger: true,
      }
    : {
        title: `${confirmation.user.active ? "Disable" : "Enable"} ${confirmation.user.display_name}?`,
        description: confirmation.user.active
          ? "The account will no longer be allowed to connect until it is enabled again."
          : "The account will be allowed to connect within its configured limits.",
        label: confirmation.user.active ? "Disable user" : "Enable user",
        danger: confirmation.user.active,
      });

  return (
    <div className="page-stack">
      <header className="page-header">
        <div>
          <p className="eyebrow">Account administration</p>
          <h1>Users</h1>
          <p>Create accounts and control hotspot access, traffic limits, devices, and live sessions.</p>
        </div>
        <button className="button button-primary" onClick={() => { setEditorError(null); setEditor({ mode: "create" }); }}>Add user</button>
      </header>

      <section className="toolbar" aria-label="User filters">
        <form className="search-form" role="search" onSubmit={(event) => {
          event.preventDefault();
          const nextSearch = searchInput.trim();
          setActiveSearch(nextSearch);
          void loadUsers(nextSearch);
        }}>
          <label htmlFor="user-search">Search users</label>
          <div className="search-control">
            <input id="user-search" type="search" value={searchInput} onChange={(event) => setSearchInput(event.target.value)} placeholder="Name or username" />
            <button className="button button-secondary" type="submit">Search</button>
          </div>
        </form>
        <div className="results-count" aria-live="polite"><strong>{users.length}</strong><span>{users.length === 1 ? "result" : "results"}</span></div>
      </section>

      {notice && <div className="notice" role="status"><span>{notice}</span><button aria-label="Dismiss notification" onClick={() => setNotice(null)}>×</button></div>}

      {loading && <LoadingPanel label="Loading users" />}
      {!loading && error && (
        <StatePanel title="Could not load users" description="The management API is unavailable. Check the backend connection and retry." tone="error" action={<button className="button button-secondary" onClick={() => void loadUsers(activeSearch)}>Retry</button>} />
      )}
      {!loading && !error && users.length === 0 && (
        <StatePanel
          title={activeSearch ? "No users match your search" : "No hotspot users yet"}
          description={activeSearch ? "Try another name or username." : "Create the first account to start managing hotspot access."}
          action={activeSearch
            ? <button className="button button-secondary" onClick={() => { setSearchInput(""); setActiveSearch(""); void loadUsers(""); }}>Clear search</button>
            : <button className="button button-primary" onClick={() => setEditor({ mode: "create" })}>Add user</button>}
        />
      )}
      {!loading && !error && users.length > 0 && (
        <section className="content-section user-list-section">
          <UsersTable
            users={users}
            onSelect={(selected) => setSelectedUsername(selected.mikrotik_username)}
            actions={(listedUser) => (
              <div className="table-action-group">
                <button className="button button-ghost button-small" aria-label={`Edit ${listedUser.display_name}`} onClick={() => { setEditorError(null); setEditor({ mode: "edit", user: listedUser }); }}>Edit</button>
                <button className="button button-ghost button-small" aria-label={`${listedUser.active ? "Disable" : "Enable"} ${listedUser.display_name}`} onClick={() => setConfirmation({ kind: "status", user: listedUser })}>{listedUser.active ? "Disable" : "Enable"}</button>
                <button className="button button-danger-ghost button-small" aria-label={`Delete ${listedUser.display_name}`} onClick={() => setConfirmation({ kind: "delete", user: listedUser })}>Delete</button>
              </div>
            )}
          />
        </section>
      )}

      {editor && (
        <UserFormDialog
          mode={editor.mode}
          user={editor.mode === "edit" ? editor.user : undefined}
          busy={editorBusy}
          error={editorError}
          onClose={() => setEditor(null)}
          onSubmit={saveUser}
        />
      )}

      {confirmation && confirmationCopy && (
        <ConfirmDialog
          title={confirmationCopy.title}
          description={confirmationCopy.description}
          confirmLabel={confirmationCopy.label}
          danger={confirmationCopy.danger}
          busy={confirmationBusy}
          onCancel={() => setConfirmation(null)}
          onConfirm={runConfirmedAction}
        />
      )}

      {selectedUsername && (
        <UserDetailsDialog
          username={selectedUsername}
          onClose={() => setSelectedUsername(null)}
          onChanged={() => void loadUsers(activeSearch)}
        />
      )}
    </div>
  );
}
