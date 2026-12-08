import * as vscode from "vscode";
import { constants } from "node:fs";
import { copyFile, mkdir, readdir } from "node:fs/promises";
import * as path from "node:path";
import { SidebarProvider } from "./SidebarProvider";

export function activate(context: vscode.ExtensionContext): void {
  const sidebar = new SidebarProvider(context);
  context.subscriptions.push(
    sidebar,
    vscode.window.registerWebviewViewProvider("repolens.chatView", sidebar),
    vscode.workspace.onDidChangeWorkspaceFolders(() => sidebar.workspaceChanged()),
    vscode.workspace.onDidGrantWorkspaceTrust(() => sidebar.workspaceChanged()),
    vscode.workspace.onDidChangeConfiguration((event) => {
      if (event.affectsConfiguration("repolens")) {
        sidebar.workspaceChanged();
      }
    }),
    vscode.commands.registerCommand("repolens.openDemo", async () => {
      try {
        const source = vscode.Uri.joinPath(context.extensionUri, "demo", "parcel_service").fsPath;
        const parent = path.join(context.globalStorageUri.fsPath, "samples");
        const target = path.join(parent, "parcel-service");
        await mkdir(target, { recursive: true });
        for (const file of await readdir(source, { withFileTypes: true })) {
          if (file.isFile() && (file.name.endsWith(".py") || file.name === "README.md")) {
            try {
              await copyFile(path.join(source, file.name), path.join(target, file.name), constants.COPYFILE_EXCL);
            } catch (error) {
              if ((error as NodeJS.ErrnoException).code !== "EEXIST") {
                throw error;
              }
            }
          }
        }
        await vscode.commands.executeCommand("vscode.openFolder", vscode.Uri.file(target), { forceNewWindow: true });
      } catch {
        void vscode.window.showErrorMessage("Could not open the RepoLens sample repository.");
      }
    }),
  );
}
