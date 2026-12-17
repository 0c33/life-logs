# 🛠️ Tools Registry

## make_dir
- **Purpose:** Create a new directory at the specified path, including parent directories if needed.
- **Args:** `directory_path` (str): Path to the new directory.
- **Example:** {'tool_use': {'tool_name': 'make_dir', 'directory_path': 'projects/new-project'}}
- **Python Implementation Snippet:**
  ```python
  def make_dir(self, directory_path):
      try:
          os.makedirs(directory_path, exist_ok=True)
          return f'✅ Directory created/verified: {directory_path}'
      except Exception as e:
          return f'❌ Error creating directory: {directory_path}, error: {e}'
  ```
