---
title: Building a Real-Time Collaborative Text Editor with React, Yjs, and WebSockets
description: Learn how to construct a production-ready real-time collaborative document
  editor using Conflict-Free Replicated Data Types (CRDTs) with Yjs, Tiptap, and WebSockets.
category: tech-tutorials
date: '2026-12-14'
tags:
- react
- yjs
- websockets
- crdt
- javascript
---

# Building a Real-Time Collaborative Text Editor with React, Yjs, and WebSockets

Real-time collaboration has become a standard feature for modern SaaS applications like Notion, Figma, and Google Docs. Implementing concurrent editing without text corruption or overwrites requires specialized data structures known as **Conflict-Free Replicated Data Types (CRDTs)**.

In this guide, you will build a production-grade collaborative text editor using **Yjs** (a high-performance CRDT implementation), **Tiptap** (a headless rich-text editor framework for React), and a Node.js WebSocket backend server.

---

## Understanding CRDTs vs. Operational Transformation

Before diving into code, it is important to understand why Yjs and CRDTs are preferred over legacy Operational Transformation (OT) systems like those used in Google Docs.

| Feature | Operational Transformation (OT) | Conflict-Free Replicated Data Types (CRDT) |
| :--- | :--- | :--- |
| **Architecture** | Centralized server required to transform operations | Peer-to-peer or server-assisted decentralized state |
| **Offline Support** | Complex; requires full server re-sync protocol | Native; local offline edits merge automatically |
| **Network Overhead** | Low bandwidth, high round-trip latency dependency | Slightly higher state payload, zero latency blocking |
| **Scalability** | Hard to scale horizontally due to central state lock | Scalable horizontally via pub/sub messaging layers |

---

## System Architecture

The architecture consists of three core components:

1. **Frontend Editor**: React app wrapped with Tiptap rich-text extensions.
2. **Yjs Document (`Y.Doc`)**: Manages the shared document state and resolves editing conflicts locally.
3. **WebSocket Provider (`y-websocket`)**: Syncs Yjs binary update vectors across clients in real time.

```
[ Client A (React + Yjs) ] <---> [ y-websocket Server ] <---> [ Client B (React + Yjs) ]
           |                                                           |
   Local CRDT State                                            Local CRDT State
```

---

## Step 1: Setting Up the WebSocket Synchronization Server

First, create a lightweight Node.js WebSocket server using the official `y-websocket` utility package to handle document room persistence and peer broadcast.

### Initialize the Server Directory

```bash
mkdir yjs-websocket-server
cd yjs-websocket-server
npm init -y
npm install yjs y-websocket ws dotenv
```

### Create `server.js`

```javascript
import http from 'http';
import WebSocket from 'ws';
import { setupWSConnection } from 'y-websocket/bin/utils';

const port = process.env.PORT || 1234;
const server = http.createServer((req, res) => {
  res.writeHead(200, { 'Content-Type': 'text/plain' });
  res.end('Yjs WebSocket Server Running');
});

const wss = new WebSocket.Server({ server });

wss.on('connection', (conn, req) => {
  // Extracts the document room name from URL path (e.g., ws://localhost:1234/my-document)
  const docName = req.url.slice(1) || 'default-room';
  setupWSConnection(conn, req, { docName });
});

server.listen(port, () => {
  console.log(`WebSocket server listening on port ${port}`);
});
```

Start the server:

```bash
node server.js
```

---

## Step 2: Bootstrapping the React Client

Create a modern React frontend using Vite and install the necessary dependencies.

```bash
npm create vite@latest collab-editor -- --template react-ts
cd collab-editor
npm install @tiptap/react @tiptap/pm @tiptap/starter-kit @tiptap/extension-collaboration @tiptap/extension-collaboration-cursor yjs y-websocket randomcolor
npm install --save-dev @types/randomcolor
```

---

## Step 3: Configuring the Yjs and Tiptap Integration

Create a custom editor component (`CollaborativeEditor.tsx`) that initializes the `Y.Doc` instance, opens the WebSocket connection, and maps user cursors.

### `src/CollaborativeEditor.tsx`

```typescript
import React, { useEffect, useState } from 'react';
import { useEditor, EditorContent } from '@tiptap/react';
import StarterKit from '@tiptap/starter-kit';
import Collaboration from '@tiptap/extension-collaboration';
import CollaborationCursor from '@tiptap/extension-collaboration-cursor';
import * as Y from 'yjs';
import { WebsocketProvider } from 'y-websocket';
import randomcolor from 'randomcolor';

interface CollaborativeEditorProps {
  docName: string;
  userName: string;
}

export const CollaborativeEditor: React.FC<CollaborativeEditorProps> = ({ docName, userName }) => {
  const [provider, setProvider] = useState<WebsocketProvider | null>(null);
  const [status, setStatus] = useState<'connecting' | 'connected' | 'disconnected'>('connecting');

  // Generate a persistent user cursor color for this session
  const userColor = React.useMemo(() => randomcolor({ luminosity: 'dark' }), []);

  // Create persistent Yjs Document instance
  const ydoc = React.useMemo(() => new Y.Doc(), [docName]);

  useEffect(() => {
    // Initialize WebSocket connection to our Node.js server
    const wsProvider = new WebsocketProvider(
      'ws://localhost:1234',
      docName,
      ydoc
    );

    wsProvider.on('status', (event: { status: 'connecting' | 'connected' | 'disconnected' }) => {
      setStatus(event.status);
    });

    setProvider(wsProvider);

    return () => {
      wsProvider.destroy();
      ydoc.destroy();
    };
  }, [docName, ydoc]);

  const editor = useEditor(
    {
      extensions: [
        StarterKit.configure({
          history: false, // History must be handled by Yjs, not Tiptap natively
        }),
        Collaboration.configure({
          document: ydoc,
        }),
        provider
          ? CollaborationCursor.configure({
              provider: provider,
              user: {
                name: userName,
                color: userColor,
              },
            })
          : null,
      ].filter(Boolean) as any,
    },
    [provider]
  );

  if (!editor) {
    return <div>Loading editor environment...</div>;
  }

  return (
    <div className="editor-container">
      <div className="editor-header">
        <span className={`status-badge ${status}`}>
          Status: {status}
        </span>
        <span className="user-badge" style={{ backgroundColor: userColor }}>
          User: {userName}
        </span>
      </div>
      <EditorContent editor={editor} className="editor-content" />
    </div>
  );
};
```

---

## Step 4: Styling and Multi-User Cursor Indicators

Add CSS styles to `src/App.css` to render multi-user remote cursors and selection highlights correctly.

```css
.editor-container {
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  padding: 1rem;
  max-width: 800px;
  margin: 2rem auto;
  font-family: system-ui, -apple-system, sans-serif;
}

.editor-header {
  display: flex;
  justify-content: space-between;
  margin-bottom: 1rem;
  padding-bottom: 0.5rem;
  border-bottom: 1px solid #f1f5f9;
}

.status-badge.connected {
  color: #16a34a;
}

.status-badge.connecting {
  color: #d97706;
}

.user-badge {
  color: white;
  padding: 0.2rem 0.6rem;
  border-radius: 4px;
  font-size: 0.875rem;
}

.editor-content {
  min-height: 300px;
  outline: none;
}

/* Tiptap Collaboration Cursors */
.ProseMirror-nodedragging {
  background: rgba(0, 0, 0, 0.05);
}

.collaboration-cursor__caret {
  border-left: 1px solid #0d0d0d;
  border-right: 1px solid #0d0d0d;
  margin-left: -1px;
  margin-right: -1px;
  pointer-events: none;
  position: relative;
  word-break: normal;
}

.collaboration-cursor__label {
  border-radius: 3px 3px 3px 0;
  color: #fff;
  font-size: 12px;
  font-style: normal;
  font-weight: 600;
  left: -1px;
  line-height: normal;
  padding: 0.1rem 0.3rem;
  position: absolute;
  top: -1.4em;
  user-select: none;
  white-space: nowrap;
}
```

---

## Step 5: Testing Concurrent Client Sessions

Update `src/App.tsx` to simulate distinct active users joining the document room.

```typescript
import { useState } from 'react';
import { CollaborativeEditor } from './CollaborativeEditor';
import './App.css';

export default function App() {
  const [name, setName] = useState(`User-${Math.floor(Math.random() * 1000)}`);
  const [room, setRoom] = useState('demo-document');

  return (
    <main className="app">
      <h1>Real-Time Collaborative Editor</h1>
      <div className="controls">
        <label>
          Display Name:
          <input value={name} onChange={(e) => setName(e.target.value)} />
        </label>
        <label>
          Room ID:
          <input value={room} onChange={(e) => setRoom(e.target.value)} />
        </label>
      </div>
      <CollaborativeEditor docName={room} userName={name} />
    </main>
  );
}
```

To verify real-time capabilities:
1. Run the server using `node server.js` on port 1234.
2. Run the Vite development server using `npm run dev`.
3. Open two side-by-side browser tabs pointing to `http://localhost:5173`.
4. Type in one browser window and observe instantaneous multi-cursor rendering and text synchronization in the adjacent window.

---

## Production Considerations

### 1. Document Persistence
To prevent state loss when all WebSocket clients disconnect, integrate a server-side storage database adapter using `y-leveldb` or SQLite.

```javascript
import { LeveldbPersistence } from 'y-leveldb';

const ldb = new LeveldbPersistence('./storage-directory');

// Bind document updates automatically to LevelDB
setupWSConnection(conn, req, {
  docName,
  persistence: {
    bindState: async (docName, ydoc) => {
      const persistedYdoc = await ldb.getYDoc(docName);
      const newUpdates = Y.encodeStateAsUpdate(ydoc);
      Y.applyUpdate(persistedYdoc, newUpdates);
      Y.applyUpdate(ydoc, Y.encodeStateAsUpdate(persistedYdoc));
      
      ydoc.on('update', async (update) => {
        await ldb.storeUpdate(docName, update);
      });
    },
    writeState: async () => {}
  }
});
```

### 2. Horizontal Scaling via Redis Pub/Sub
When scaling across multiple Node.js instances behind a load balancer, standard WebSocket connections must sync state across processes. Implement `y-redis` to publish updates across cluster instances.

### 3. Authentication & Authorization
Authenticate incoming WebSocket connections within the `connection` handler before calling `setupWSConnection` by validating JWT tokens passed via query parameters:

```javascript
wss.on('connection', (conn, req) => {
  const token = new URLSearchParams(req.url.split('?')[1]).get('token');
  if (!verifyToken(token)) {
    conn.close(4001, 'Unauthorized');
    return;
  }
  // Proceed with setup
});
```

---

## Frequently Asked Questions

### How does Yjs handle offline network disconnections?
When a network connection drops, local user edits continue writing directly to the client's local `Y.Doc`. Upon reconnection, the `y-websocket` provider calculates state differences using vector clocks (`Y.encodeStateVector`) and sends only missing update deltas, merging state cleanly without data loss.

### What is the maximum number of concurrent users per document?
Yjs easily supports 100+ concurrent editors per document room in browser environments due to its low memory overhead and highly optimized binary encoding format. For thousands of passive viewers, use read-only WebSocket channels or server-side snapshot rendering.

### Can Yjs be used with rich text formats other than Tiptap?
Yes. Yjs provides official bindings for multiple popular front-end editors, including Monaco Editor, CodeMirror, Quill, and Slate.
