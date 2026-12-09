#include "PluginEditor.h"

VstAiDemoAudioProcessorEditor::VstAiDemoAudioProcessorEditor(VstAiDemoAudioProcessor& p)
    : juce::AudioProcessorEditor(&p), processor(p)
{
    // Setup title label
    titleLabel.setText("SimpleDelay", juce::dontSendNotification);
    titleLabel.setJustificationType(juce::Justification::centred);
    addAndMakeVisible(titleLabel);

    // Setup delay time label
    delayLabel.setText("Delay Time (ms)", juce::dontSendNotification);
    delayLabel.setJustificationType(juce::Justification::centred);
    addAndMakeVisible(delayLabel);

    // Setup delay slider (rotary knob)
    delaySlider.setSliderStyle(juce::Slider::Rotary);
    delaySlider.setTextBoxStyle(juce::Slider::TextBoxBelow, false, 60, 20);
    delaySlider.setTextValueSuffix(" ms");
    addAndMakeVisible(delaySlider);

    // Create slider attachment to link with parameter
    delayAttachment = std::make_unique<juce::AudioProcessorValueTreeState::SliderAttachment>(
        processor.apvts, "delayTime", delaySlider);

    setSize(300, 350);
}

void VstAiDemoAudioProcessorEditor::paint(juce::Graphics& g)
{
    g.fillAll(juce::Colours::darkgrey);
}

void VstAiDemoAudioProcessorEditor::resized()
{
    auto bounds = getLocalBounds();

    // Title at the top
    titleLabel.setBounds(bounds.removeFromTop(50));

    // Delay label above the knob
    delayLabel.setBounds(bounds.removeFromTop(30).reduced(10, 0));

    // Center the rotary knob
    auto knobBounds = bounds.reduced(40, 40);
    delaySlider.setBounds(knobBounds.withSizeKeepingCentre(150, 150));
}
