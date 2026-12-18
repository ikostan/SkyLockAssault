"""Write the project's folder and file tree to project_structure.txt.

Run it from the project root. It skips tool and cache folders such as .git and
.godot, so the result is easy to copy or upload.
"""

import os


def generate_tree(startpath, exclude_dirs=None):
    """Build an indented text tree of the folders and files under a path.

    Args:
        startpath: Folder to scan. A trailing slash is ignored.
        exclude_dirs: Folder names to skip at any depth. When None, skips .git,
            .godot, __pycache__, node_modules and .github.

    Returns:
        One line per folder (ending in "/") and per file, indented four spaces
        per level, joined with newlines.
    """
    if exclude_dirs is None:
        exclude_dirs = {".git", ".godot", "__pycache__", "node_modules", ".github"}

    output = []
    for root, dirs, files in os.walk(startpath):
        # Filter out excluded directories
        dirs[:] = [d for d in dirs if d not in exclude_dirs]

        # Depth from relpath, not by cutting startpath out of root: a trailing
        # slash would otherwise put first-level entries at depth 0. startpath
        # itself is never rewritten, so ".." after a symlink still scans the
        # folder the system resolves it to (PR #1359 review).
        relative = os.path.relpath(root, startpath)
        level = 0 if relative == os.curdir else relative.count(os.sep) + 1
        indent = " " * 4 * (level)
        name = os.path.realpath(root) if level == 0 else root
        output.append(f"{indent}{os.path.basename(name)}/")

        sub_indent = " " * 4 * (level + 1)
        for file_name in files:
            # You can add file extensions to exclude here if needed
            output.append(f"{sub_indent}{file_name}")

    return "\n".join(output)


if __name__ == "__main__":
    # Get the current directory where the script is run
    project_root = os.getcwd()
    tree_structure = generate_tree(project_root)

    # Save to a file for easy copying/uploading
    with open("project_structure.txt", "w", encoding="utf-8") as f:
        f.write(tree_structure)

    print("Scan complete! Results saved to project_structure.txt")
