from pathlib import Path
import export_selected_decisions as original
def main():
    original.A=original.H/'capacity_extension/analysis'
    original.OUT=original.A/'selected_decisions'
    original.main()
if __name__=='__main__':main()
